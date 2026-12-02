from django.shortcuts import get_object_or_404
from django.db.models import Avg
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.generics import ListCreateAPIView, ListAPIView
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from apps.authentication.models import ProfessionalProfile, User

from django.db import transaction

from .models import AdminAuditLog, AfterSalesClaim, Notification, ProfessionalContent, Rating, SupportTicket, SupportTicketMessage, UrgentStrike, VisitRequest
from .services import URGENT_STRIKE_LIMIT, active_strike_count, add_urgent_strike, expire_pending_requests, revoke_urgent_strike
from .serializers import AdminStrikeCreateSerializer, StrikeAppealSerializer, StrikeReasonSerializer, UrgentStrikeSerializer, AdminContentSerializer, AdminRatingSerializer, ClaimSerializer, ContentProgressSerializer, ContentSerializer, NotificationSerializer, RatingReportSerializer, RatingSerializer, RejectSerializer, SupportTicketMessageSerializer, TicketSerializer, VisitRequestSerializer


class IsRoleAdmin(BasePermission):
	def has_permission(self, request, view):
		return bool(request.user and request.user.is_authenticated and request.user.role == request.user.Role.ADMIN)


class AdminPagination(PageNumberPagination):
	page_size = 20
	page_size_query_param = 'page_size'
	max_page_size = 100


def notify(recipient, title, message, visit=None):
	return Notification.objects.create(recipient=recipient, title=title, message=message, related_visit=visit)


class VisitListCreateView(ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = VisitRequestSerializer

	def get_queryset(self):
		expire_pending_requests()
		user = self.request.user
		if user.role == user.Role.PROFESSIONAL:
			return VisitRequest.objects.filter(professional__user=user).select_related('client', 'professional', 'specialty')
		return VisitRequest.objects.filter(client=user).select_related('professional', 'specialty')

	def perform_create(self, serializer):
		visit = serializer.save()
		notify_new_visit(visit)


def notify_new_visit(visit):
	"""Avisa al profesional que un cliente le envió una solicitud de visita."""
	if visit.is_urgent:
		return notify(
			visit.professional.user,
			'Nueva solicitud URGENTE',
			f'Tienes 3 horas para aceptar la solicitud urgente #{visit.pk}. '
			'Si no la aceptas a tiempo recibirás un strike.',
			visit,
		)
	client_name = visit.client.get_full_name() or 'Un cliente'
	service = visit.specialty.name if visit.specialty_id else 'un servicio'
	when = ''
	if visit.visit_date:
		when = f" para el {visit.visit_date.strftime('%d-%m-%Y')}"
		if visit.visit_time:
			when += f' ({visit.visit_time})'
	place = f' en {visit.commune}' if visit.commune else ''
	return notify(
		visit.professional.user,
		'Nueva solicitud de visita',
		f'{client_name} te pidió una visita por {service}{when}{place}. '
		'Revísala en «Solicitudes» y acéptala o recházala antes de que venza.',
		visit,
	)


class VisitActionView(APIView):
	permission_classes = [IsAuthenticated]

	def post(self, request, pk, action):
		# Vence primero lo que superó su plazo (p. ej. urgencias de más de 3 horas).
		expire_pending_requests()
		visit = get_object_or_404(VisitRequest.objects.select_related('client', 'professional__user'), pk=pk)
		try:
			if action == 'accept':
				self._professional_only(request, visit)
				visit.accept()
				notify(visit.client, 'Solicitud aceptada', 'El profesional aceptó tu solicitud.', visit)
			elif action == 'reject':
				self._professional_only(request, visit)
				data = RejectSerializer(data=request.data)
				data.is_valid(raise_exception=True)
				visit.reject(data.validated_data['reason'])
				notify(visit.client, 'Solicitud rechazada', data.validated_data['reason'], visit)
			elif action == 'cancel':
				self._client_only(request, visit)
				if visit.status not in (VisitRequest.Status.PENDING, VisitRequest.Status.ACCEPTED):
					raise ValueError('Solo se pueden cancelar solicitudes pendientes o aceptadas.')
				visit.cancel()
				visit.cancelled_by = 'CLIENT'
				visit.cancel_reason = request.data.get('reason', '').strip()[:500]
				visit.save(update_fields=['cancelled_by', 'cancel_reason', 'updated_at'])
				notify(visit.professional.user, 'Solicitud cancelada', 'El cliente canceló la solicitud.', visit)
			elif action == 'cancel_professional':
				self._professional_only(request, visit)
				visit.cancel_by_professional(request.data.get('reason', '').strip())
				notify(visit.client, 'Solicitud cancelada por el profesional', visit.cancel_reason, visit)
			elif action == 'finish':
				self._professional_only(request, visit)
				visit.finish_by_professional()
				notify(visit.client, 'Confirma la finalización', 'El profesional informó que terminó el servicio.', visit)
			elif action == 'confirm':
				self._client_only(request, visit)
				visit.confirm_by_client()
				notify(visit.professional.user, 'Servicio confirmado', 'El cliente confirmó la finalización.', visit)
			else:
				return Response({'detail': 'Acción no soportada.'}, status=status.HTTP_400_BAD_REQUEST)
		except PermissionDenied:
			raise
		except ValueError as error:
			if 'permisos' in str(error):
				raise PermissionDenied(str(error))
			return Response({'detail': str(error)}, status=status.HTTP_409_CONFLICT)
		return Response(VisitRequestSerializer(visit, context={'request': request}).data)

	@staticmethod
	def _professional_only(request, visit):
		if request.user != visit.professional.user:
			raise ValueError('No tienes permisos para esta solicitud.')

	@staticmethod
	def _client_only(request, visit):
		if request.user != visit.client:
			raise ValueError('No tienes permisos para esta solicitud.')


class RatingListCreateView(ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = RatingSerializer
	queryset = Rating.objects.all()

	def get_queryset(self):
		user = self.request.user
		queryset = Rating.objects.select_related('author', 'target', 'trade__category', 'visit')
		if user.role == user.Role.ADMIN:
			return queryset
		visit_id = self.request.query_params.get('visit')
		if visit_id:
			return queryset.filter(visit_id=visit_id).filter(
				visit__client=user
			) | queryset.filter(visit_id=visit_id, visit__professional__user=user)
		if self.request.query_params.get('mine') == '1':
			return queryset.filter(author=user)
		return queryset.filter(target=user, is_visible=True)


class RatingReportView(APIView):
	permission_classes = [IsAuthenticated]

	def post(self, request, pk):
		rating = get_object_or_404(
			Rating.objects.select_related('visit'),
			pk=pk,
		)
		if request.user not in (rating.visit.client, rating.visit.professional.user):
			raise PermissionDenied('Solo los participantes del servicio pueden reportar esta valoración.')
		serializer = RatingReportSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		rating.is_reported = True
		rating.report_reason = serializer.validated_data['reason']
		rating.save(update_fields=['is_reported', 'report_reason'])
		for admin in User.objects.filter(role=User.Role.ADMIN, is_active=True):
			notify(admin, 'Valoración reportada', rating.report_reason, rating.visit)
		return Response(RatingSerializer(rating).data)


class AdminRatingListView(ListAPIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]
	serializer_class = AdminRatingSerializer
	pagination_class = AdminPagination

	def get_queryset(self):
		"""Filtros: reported, review (reportados, trato bajo o palabras ofensivas), author_role
		(CLIENT: de clientes a profesionales; PROFESSIONAL: de profesionales a clientes), visible,
		author (id de quien escribe) y q (texto del comentario)."""
		from .moderation import LOW_TREATMENT, flagged_terms, needs_review_q

		params = self.request.query_params
		queryset = Rating.objects.select_related('author', 'target', 'trade__category', 'visit')
		reported = params.get('reported')
		if reported in ('true', 'false'):
			queryset = queryset.filter(is_reported=reported == 'true')
		if params.get('review') == 'true':
			# La base filtra por subcadena (rápido, pero «trata» contiene «rata»); aquí se confirma
			# con palabras completas antes de paginar.
			candidates = Rating.objects.filter(pk__in=queryset.values('pk')).filter(needs_review_q()).only(
				'pk', 'comment', 'treatment', 'is_reported',
			)
			queryset = queryset.filter(pk__in=[
				rating.pk for rating in candidates
				if rating.is_reported or rating.treatment <= LOW_TREATMENT or flagged_terms(rating.comment)
			])
		if params.get('author_role') in (User.Role.CLIENT, User.Role.PROFESSIONAL):
			queryset = queryset.filter(author__role=params['author_role'])
		if params.get('visible') in ('true', 'false'):
			queryset = queryset.filter(is_visible=params['visible'] == 'true')
		if (params.get('author') or '').isdigit():
			queryset = queryset.filter(author_id=int(params['author']))
		if params.get('q', '').strip():
			queryset = queryset.filter(comment__icontains=params['q'].strip())
		return queryset.order_by('-created_at', '-pk')


class AdminRatingVisibilityView(APIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def post(self, request, pk, action):
		if action not in ('hide', 'show'):
			return Response({'detail': 'Acción no soportada.'}, status=status.HTTP_400_BAD_REQUEST)
		rating = get_object_or_404(Rating, pk=pk)
		rating.is_visible = action == 'show'
		rating.save(update_fields=['is_visible'])
		if rating.target.role == User.Role.PROFESSIONAL:
			profile = get_object_or_404(ProfessionalProfile, user=rating.target)
			scores = Rating.objects.filter(
				target=rating.target,
				trade__isnull=False,
				is_visible=True,
			).aggregate(
				quality=Avg('quality'),
				punctuality=Avg('punctuality'),
				treatment=Avg('treatment'),
			)
			profile.rating_avg = sum(value or 0 for value in scores.values()) / 3
			profile.save(update_fields=['rating_avg'])
		AdminAuditLog.objects.create(
			administrator=request.user,
			action=f'rating_{action}',
			reason=(
				request.data.get('reason').strip()
				if isinstance(request.data.get('reason'), str) and request.data.get('reason').strip()
				else f'Valoración {action}.'
			),
			target_type='Rating',
			target_id=rating.pk,
		)
		return Response(AdminRatingSerializer(rating).data)


class ClaimListCreateView(ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = ClaimSerializer

	def get_queryset(self):
		user = self.request.user
		if user.role == user.Role.ADMIN:
			return AfterSalesClaim.objects.all()
		return AfterSalesClaim.objects.filter(visit__client=user) | AfterSalesClaim.objects.filter(visit__professional__user=user)


class ClaimActionView(APIView):

	permission_classes = [IsAuthenticated]

	def post(self, request, pk, action):
		claim = get_object_or_404(AfterSalesClaim.objects.select_related('visit__professional__user'), pk=pk)
		if action == 'respond':
			if request.user != claim.visit.professional.user or claim.status not in (
				AfterSalesClaim.Status.OPEN,
				AfterSalesClaim.Status.MEDIATED,
			):
				raise PermissionDenied('No puedes responder este reclamo.')
			response = request.data.get('response', '').strip()
			if not response:
				return Response({'detail': 'La respuesta es obligatoria.'}, status=status.HTTP_400_BAD_REQUEST)
			claim.professional_response = response
			claim.status = AfterSalesClaim.Status.PROFESSIONAL_RESPONDED
			claim.save(update_fields=['professional_response', 'status'])
			notify(claim.client, 'Respuesta de posventa', response)
		elif action == 'escalate':
			if request.user not in (claim.client, claim.visit.professional.user):
				raise PermissionDenied('No puedes escalar este reclamo.')
			claim.status = AfterSalesClaim.Status.ESCALATED
			claim.save(update_fields=['status'])
		elif action == 'resolve':
			if request.user.role != request.user.Role.ADMIN:
				raise PermissionDenied('Solo un administrador puede resolver reclamos.')
			resolution = request.data.get('resolution', '').strip()
			if not resolution:
				return Response({'detail': 'La resolución es obligatoria.'}, status=status.HTTP_400_BAD_REQUEST)
			claim.admin_resolution = resolution
			claim.status = AfterSalesClaim.Status.RESOLVED
			claim.resolved_at = timezone.now()
			claim.save(update_fields=['admin_resolution', 'status', 'resolved_at'])
			AdminAuditLog.objects.create(administrator=request.user, action='resolve_claim', reason=resolution, target_type='AfterSalesClaim', target_id=claim.pk)
			notify(claim.client, 'Reclamo resuelto', resolution)
			notify(claim.visit.professional.user, 'Reclamo resuelto', resolution)
		elif action == 'mediate':
			if request.user.role != request.user.Role.ADMIN:
				raise PermissionDenied('Solo un administrador puede mediar reclamos.')
			message = request.data.get('message', '').strip()
			if not message:
				return Response({'detail': 'El mensaje de mediación es obligatorio.'}, status=status.HTTP_400_BAD_REQUEST)
			claim.admin_message = message
			claim.status = AfterSalesClaim.Status.MEDIATED
			claim.save(update_fields=['admin_message', 'status'])
			AdminAuditLog.objects.create(
				administrator=request.user,
				action='mediate_claim',
				reason=message,
				target_type='AfterSalesClaim',
				target_id=claim.pk,
			)
			notify(claim.client, 'Mediación de reclamo', message)
			notify(claim.visit.professional.user, 'Mediación de reclamo', message)
		else:
			return Response({'detail': 'Acción no soportada.'}, status=status.HTTP_400_BAD_REQUEST)
		return Response(ClaimSerializer(claim).data)


class TicketListCreateView(ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = TicketSerializer

	def get_queryset(self):
		queryset = SupportTicket.objects.select_related('user')
		if self.request.user.role != self.request.user.Role.ADMIN:
			queryset = queryset.filter(user=self.request.user)
		status_filter = self.request.query_params.get('status')
		if status_filter:
			queryset = queryset.filter(status=status_filter)
		category_filter = self.request.query_params.get('category')
		if category_filter:
			queryset = queryset.filter(category=category_filter)
		return queryset.order_by('-created_at', '-pk')

	def perform_create(self, serializer):
		ticket = serializer.save()
		for admin in User.objects.filter(role=User.Role.ADMIN, is_active=True):
			notify(admin, 'Nuevo ticket de soporte', ticket.subject, ticket.visit)


class TicketResolveView(APIView):
	permission_classes = [IsAuthenticated]

	def post(self, request, pk):
		if request.user.role != request.user.Role.ADMIN:
			raise PermissionDenied('Solo un administrador puede resolver tickets.')
		ticket = get_object_or_404(SupportTicket, pk=pk)
		response = request.data.get('response', '').strip()
		if not response:
			return Response({'detail': 'La respuesta es obligatoria.'}, status=status.HTTP_400_BAD_REQUEST)
		ticket.response = response
		ticket.status = SupportTicket.Status.RESOLVED
		ticket.save(update_fields=['response', 'status', 'updated_at'])
		SupportTicketMessage.objects.create(ticket=ticket, sender=request.user, body=response)
		AdminAuditLog.objects.create(administrator=request.user, action='resolve_ticket', reason=response, target_type='SupportTicket', target_id=ticket.pk)
		notify(ticket.user, 'Ticket resuelto', response)
		return Response(TicketSerializer(ticket).data)


class TicketMessagesView(APIView):
	permission_classes = [IsAuthenticated]

	def get_ticket(self, request, pk):
		ticket = get_object_or_404(SupportTicket.objects.select_related('user'), pk=pk)
		if request.user.role != request.user.Role.ADMIN and ticket.user_id != request.user.pk:
			raise PermissionDenied('No puedes acceder a este ticket.')
		return ticket

	def get(self, request, pk):
		ticket = self.get_ticket(request, pk)
		return Response(SupportTicketMessageSerializer(
			ticket.messages.select_related('sender'),
			many=True,
		).data)

	def post(self, request, pk):
		ticket = self.get_ticket(request, pk)
		serializer = SupportTicketMessageSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		message = serializer.save(ticket=ticket, sender=request.user)
		if request.user.role == request.user.Role.ADMIN:
			notify(ticket.user, 'Nuevo mensaje de soporte', message.body, ticket.visit)
		else:
			ticket.status = SupportTicket.Status.OPEN
			ticket.save(update_fields=['status', 'updated_at'])
			for admin in User.objects.filter(role=request.user.Role.ADMIN, is_active=True):
				notify(admin, 'Nuevo mensaje de soporte', message.body, ticket.visit)
		return Response(
			SupportTicketMessageSerializer(message).data,
			status=status.HTTP_201_CREATED,
		)


class TicketStatusView(APIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def patch(self, request, pk):
		ticket = get_object_or_404(SupportTicket, pk=pk)
		status_value = request.data.get('status')
		if status_value not in (SupportTicket.Status.OPEN, SupportTicket.Status.IN_REVIEW):
			return Response({'detail': 'El estado debe ser OPEN o IN_REVIEW.'}, status=status.HTTP_400_BAD_REQUEST)
		ticket.status = status_value
		ticket.save(update_fields=['status', 'updated_at'])
		reason = request.data.get('reason')
		AdminAuditLog.objects.create(
			administrator=request.user,
			action='ticket_status_change',
			reason=reason.strip() if isinstance(reason, str) and reason.strip() else status_value,
			target_type='SupportTicket',
			target_id=ticket.pk,
		)
		return Response(TicketSerializer(ticket).data)


class NotificationListView(ListAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = NotificationSerializer

	def get_queryset(self):
		return Notification.objects.filter(recipient=self.request.user)


class NotificationReadView(APIView):
	permission_classes = [IsAuthenticated]

	def post(self, request, pk):
		notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
		notification.is_read = True
		notification.save(update_fields=['is_read'])
		return Response(NotificationSerializer(notification).data)


class NotificationReadAllView(APIView):
	permission_classes = [IsAuthenticated]

	def post(self, request):
		updated = Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
		return Response({'updated': updated})


class ProfessionalContentListView(ListAPIView):
	permission_classes = [IsAuthenticated]
	serializer_class = ContentSerializer
	queryset = ProfessionalContent.objects.filter(is_visible=True).order_by('module', 'order')

	def get(self, request, *args, **kwargs):
		if request.user.role != request.user.Role.PROFESSIONAL:
			return Response({'detail': 'Solo los profesionales pueden acceder.'}, status=status.HTTP_403_FORBIDDEN)
		return super().get(request, *args, **kwargs)


class ContentProgressCreateView(APIView):
	permission_classes = [IsAuthenticated]

	def get_professional(self, request):
		if self.request.user.role != self.request.user.Role.PROFESSIONAL:
			raise PermissionDenied('Solo los profesionales pueden registrar progreso.')
		return get_object_or_404(ProfessionalProfile, user=request.user)

	def get(self, request):
		professional = self.get_professional(request)
		return Response(ContentProgressSerializer(
			professional.content_progress.select_related('content'),
			many=True,
		).data)

	def post(self, request):
		professional = self.get_professional(request)
		serializer = ContentProgressSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		progress = serializer.save(professional=professional)
		return Response(ContentProgressSerializer(progress).data, status=status.HTTP_201_CREATED)


class AdminContentListCreateView(APIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def get(self, request):
		# Incluye los ocultos y su `is_visible`, para poder volver a publicarlos.
		return Response(AdminContentSerializer(
			ProfessionalContent.objects.all().order_by('module', 'order', 'id'),
			many=True,
		).data)

	def post(self, request):
		serializer = AdminContentSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		content = serializer.save()
		AdminAuditLog.objects.create(
			administrator=request.user,
			action='create_professional_content',
			reason=content.title,
			target_type='ProfessionalContent',
			target_id=content.pk,
		)
		return Response(AdminContentSerializer(content).data, status=status.HTTP_201_CREATED)


class AdminContentDetailView(APIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def patch(self, request, pk):
		content = get_object_or_404(ProfessionalContent, pk=pk)
		serializer = AdminContentSerializer(content, data=request.data, partial=True)
		serializer.is_valid(raise_exception=True)
		content = serializer.save()
		AdminAuditLog.objects.create(
			administrator=request.user,
			action='update_professional_content',
			reason=content.title,
			target_type='ProfessionalContent',
			target_id=content.pk,
		)
		return Response(AdminContentSerializer(content).data)

	def delete(self, request, pk):
		content = get_object_or_404(ProfessionalContent, pk=pk)
		content.is_visible = False
		content.save(update_fields=['is_visible'])
		AdminAuditLog.objects.create(
			administrator=request.user,
			action='hide_professional_content',
			reason=content.title,
			target_type='ProfessionalContent',
			target_id=content.pk,
		)
		return Response(status=status.HTTP_204_NO_CONTENT)


class AdminStatsView(APIView):
	"""Indicadores heredados. El panel usa GET /api/auth/admin/stats/, más completo y sin contar
	administradores; esta ruta se mantiene por compatibilidad (aquí `users` sí los incluye)."""
	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def get(self, request):
		from django.db.models import Count
		from apps.authentication.models import User
		return Response({
			'users': User.objects.count(),
			'professionals': ProfessionalProfile.objects.count(),
			'verified_professionals': ProfessionalProfile.objects.filter(
				verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			).count(),
			'requests_by_status': {
				row['status']: row['count']
				for row in VisitRequest.objects.order_by().values('status').annotate(count=Count('id'))
			},
			'claims_by_status': {
				row['status']: row['count']
				for row in AfterSalesClaim.objects.order_by().values('status').annotate(count=Count('id'))
			},
		})


class AdminAuditLogView(ListAPIView):
	permission_classes = [IsAuthenticated, IsRoleAdmin]
	pagination_class = AdminPagination

	def get_queryset(self):
		queryset = AdminAuditLog.objects.select_related('administrator')
		user_id = self.request.query_params.get('user')
		action = self.request.query_params.get('action')
		date_from = self.request.query_params.get('from')
		date_to = self.request.query_params.get('to')
		if user_id:
			try:
				user_id = int(user_id)
			except (TypeError, ValueError):
				raise ValidationError({'user': 'Debe ser un id numérico.'})
			queryset = queryset.filter(target_type='User', target_id=user_id)
		if action:
			queryset = queryset.filter(action=action)
		if date_from:
			parsed_from = parse_date(date_from)
			if parsed_from is None:
				raise ValidationError({'from': 'Usa una fecha con formato AAAA-MM-DD.'})
			queryset = queryset.filter(created_at__date__gte=parsed_from)
		if date_to:
			parsed_to = parse_date(date_to)
			if parsed_to is None:
				raise ValidationError({'to': 'Usa una fecha con formato AAAA-MM-DD.'})
			queryset = queryset.filter(created_at__date__lte=parsed_to)
		return queryset

	def list(self, request, *args, **kwargs):
		page = self.paginate_queryset(self.get_queryset())
		data = [{
			'id': entry.pk,
			'administrator': entry.administrator_id,
			'administrator_name': entry.administrator.get_full_name() or entry.administrator.email,
			'administrator_email': entry.administrator.email,
			'action': entry.action,
			'reason': entry.reason,
			'target_type': entry.target_type,
			'target_id': entry.target_id,
			'created_at': entry.created_at,
		} for entry in page]
		return self.get_paginated_response(data)

# Create your views here.


def _strike_summary(professional):
	return {
		'accepts_urgent': professional.accepts_urgent,
		'active_strikes': active_strike_count(professional),
		'strike_limit': URGENT_STRIKE_LIMIT,
		'suspended_until': professional.urgent_suspended_until if professional.is_urgent_suspended else None,
	}


class ProfessionalStrikeListView(APIView):
	"""Strikes del profesional autenticado y su estado en el apartado urgente."""

	permission_classes = [IsAuthenticated]

	def get(self, request):
		if request.user.role != User.Role.PROFESSIONAL:
			raise PermissionDenied('Solo los profesionales tienen strikes.')
		expire_pending_requests()
		professional = get_object_or_404(ProfessionalProfile, user=request.user)
		return Response({
			**_strike_summary(professional),
			'strikes': UrgentStrikeSerializer(professional.urgent_strikes.select_related('professional__user'), many=True).data,
		})


class StrikeAppealView(APIView):
	"""El profesional apela un strike: se crea un ticket hacia soporte."""

	permission_classes = [IsAuthenticated]

	def post(self, request, pk):
		strike = get_object_or_404(UrgentStrike.objects.select_related('professional__user', 'visit'), pk=pk)
		if strike.professional.user_id != request.user.pk:
			raise PermissionDenied('No puedes apelar este strike.')
		if strike.status == UrgentStrike.Status.REVOKED:
			return Response({'detail': 'El strike ya fue anulado.'}, status=status.HTTP_409_CONFLICT)
		if strike.appeal_status:
			return Response({'detail': 'Este strike ya fue apelado.'}, status=status.HTTP_409_CONFLICT)
		serializer = StrikeAppealSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		message = serializer.validated_data['message']
		with transaction.atomic():
			ticket = SupportTicket.objects.create(
				user=request.user,
				visit=strike.visit,
				category=SupportTicket.Category.APPEAL,
				subject=f'Apelación de strike #{strike.pk}',
				description=message,
			)
			SupportTicketMessage.objects.create(ticket=ticket, sender=request.user, body=message)
			strike.appeal_ticket = ticket
			strike.appeal_status = UrgentStrike.AppealStatus.PENDING
			strike.save(update_fields=['appeal_ticket', 'appeal_status'])
		for admin in User.objects.filter(role=User.Role.ADMIN, is_active=True):
			notify(admin, 'Nueva apelación de strike', f'{ticket.subject}: {message}', strike.visit)
		return Response(UrgentStrikeSerializer(strike).data, status=status.HTTP_201_CREATED)


class AdminStrikeListCreateView(APIView):
	"""El administrador lista strikes (filtros: professional, status, appeal_status) o agrega uno."""

	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def get(self, request):
		expire_pending_requests()
		queryset = UrgentStrike.objects.select_related('professional__user')
		professional_id = request.query_params.get('professional')
		if professional_id:
			if not str(professional_id).isdigit():
				raise ValidationError({'professional': 'Debe ser un id numérico.'})
			queryset = queryset.filter(professional_id=professional_id)
		for param in ('status', 'appeal_status'):
			value = request.query_params.get(param)
			if value:
				queryset = queryset.filter(**{param: value.upper()})
		data = UrgentStrikeSerializer(queryset, many=True).data
		if professional_id:
			professional = get_object_or_404(ProfessionalProfile, pk=professional_id)
			return Response({**_strike_summary(professional), 'strikes': data})
		return Response(data)

	def post(self, request):
		serializer = AdminStrikeCreateSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		professional = serializer.validated_data['professional']
		reason = serializer.validated_data['reason']
		strike = add_urgent_strike(professional, reason, created_by=request.user)
		AdminAuditLog.objects.create(
			administrator=request.user,
			action='add_urgent_strike',
			reason=reason,
			target_type='ProfessionalProfile',
			target_id=professional.pk,
		)
		professional.refresh_from_db()
		return Response(
			{**UrgentStrikeSerializer(strike).data, 'summary': _strike_summary(professional)},
			status=status.HTTP_201_CREATED,
		)


class AdminStrikeActionView(APIView):
	"""Acciones del admin sobre un strike: revoke (quitarlo / aceptar apelación) o reject-appeal."""

	permission_classes = [IsAuthenticated, IsRoleAdmin]

	def post(self, request, pk, action):
		strike = get_object_or_404(UrgentStrike.objects.select_related('professional__user', 'appeal_ticket'), pk=pk)
		serializer = StrikeReasonSerializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		reason = serializer.validated_data['reason']
		if action == 'revoke':
			try:
				strike, lifted = revoke_urgent_strike(strike, request.user, reason)
			except ValueError as error:
				return Response({'detail': str(error)}, status=status.HTTP_409_CONFLICT)
			if strike.appeal_status == UrgentStrike.AppealStatus.PENDING:
				strike.appeal_status = UrgentStrike.AppealStatus.ACCEPTED
				strike.save(update_fields=['appeal_status'])
			self._close_ticket(strike, request.user, f'Apelación aceptada: {reason}')
			audit_action = 'revoke_urgent_strike'
		elif action == 'reject-appeal':
			if strike.appeal_status != UrgentStrike.AppealStatus.PENDING:
				return Response({'detail': 'El strike no tiene una apelación pendiente.'}, status=status.HTTP_409_CONFLICT)
			strike.appeal_status = UrgentStrike.AppealStatus.REJECTED
			strike.save(update_fields=['appeal_status'])
			self._close_ticket(strike, request.user, f'Apelación rechazada: {reason}')
			notify(strike.professional.user, 'Apelación rechazada', f'Tu apelación del strike #{strike.pk} fue rechazada. {reason}', strike.visit)
			audit_action = 'reject_urgent_strike_appeal'
		else:
			return Response({'detail': 'Acción no soportada.'}, status=status.HTTP_400_BAD_REQUEST)
		AdminAuditLog.objects.create(
			administrator=request.user,
			action=audit_action,
			reason=reason,
			target_type='UrgentStrike',
			target_id=strike.pk,
		)
		strike.professional.refresh_from_db()
		return Response({**UrgentStrikeSerializer(strike).data, 'summary': _strike_summary(strike.professional)})

	@staticmethod
	def _close_ticket(strike, admin, response):
		ticket = strike.appeal_ticket
		if ticket is None or ticket.status == SupportTicket.Status.RESOLVED:
			return
		ticket.response = response
		ticket.status = SupportTicket.Status.RESOLVED
		ticket.save(update_fields=['response', 'status', 'updated_at'])
		SupportTicketMessage.objects.create(ticket=ticket, sender=admin, body=response)
