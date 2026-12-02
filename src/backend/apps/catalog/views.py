from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.exceptions import NotFound, PermissionDenied
from django.utils import timezone

from apps.authentication.models import ProfessionalProfile, ProfessionalWorkPhoto, User
from .models import HomeZone, ProfessionalTrade, Specialty, TradeCategory
from .serializers import CategorySerializer, HomeZoneSerializer, ProfessionalDetailSerializer, ProfessionalResultSerializer, ProfessionalWorkPhotoSerializer, SpecialtySerializer, TradeSerializer
from .services import ProfessionalSearchService


class ProfessionalSearchPagination(PageNumberPagination):
	page_size = 20
	page_size_query_param = 'page_size'
	max_page_size = 50


class ProfessionalSearchView(ListAPIView):
	permission_classes = [AllowAny]
	serializer_class = ProfessionalResultSerializer
	pagination_class = ProfessionalSearchPagination

	def get_queryset(self):
		user = self.request.user
		return ProfessionalSearchService.search(
			keyword=self.request.query_params.get('keyword'),
			zone_id=self.request.query_params.get('zone_id'),
			category_id=self.request.query_params.get('category_id'),
			specialty_id=self.request.query_params.get('specialty_id'),
			commune=self.request.query_params.get('commune'),
			latitude=self.request.query_params.get('latitude'),
			longitude=self.request.query_params.get('longitude'),
			radius=self.request.query_params.get('radius'),
			search_names=(
				user.is_authenticated
				and user.role in (User.Role.CLIENT, User.Role.ADMIN)
			),
			urgent=self.request.query_params.get('urgent', '').lower() in ('1', 'true', 'yes'),
		)


class ProfessionalDetailView(RetrieveAPIView):
	permission_classes = [AllowAny]
	serializer_class = ProfessionalDetailSerializer

	def get_queryset(self):
		return ProfessionalProfile.objects.filter(
			verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			user__account_status=User.AccountStatus.ACTIVE,
			is_available=True,
			trades__is_active=True,
			trades__category__is_active=True,
		).select_related('user').prefetch_related('specialties', 'trades').distinct()


class CategoryListView(ListAPIView):
	permission_classes = [AllowAny]
	queryset = TradeCategory.objects.filter(is_active=True).prefetch_related('home_zones')
	serializer_class = CategorySerializer


class SpecialtyListView(ListAPIView):
	permission_classes = [AllowAny]
	serializer_class = SpecialtySerializer

	def get_queryset(self):
		queryset = Specialty.objects.filter(category__is_active=True)
		if self.request.query_params.get('category_id'):
			queryset = queryset.filter(category_id=self.request.query_params['category_id'])
		return queryset


class HomeZoneListView(ListAPIView):
	permission_classes = [AllowAny]
	queryset = HomeZone.objects.all()
	serializer_class = HomeZoneSerializer


class CommuneListView(APIView):
	permission_classes = [AllowAny]

	def get(self, request):
		communes = ProfessionalProfile.objects.filter(
			verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			user__account_status=User.AccountStatus.ACTIVE,
			is_available=True,
			trades__is_active=True,
			trades__category__is_active=True,
		).values_list('coverage_communes', flat=True).distinct()
		return Response(sorted({commune for values in communes for commune in (values or [])}))


class AvailabilityView(APIView):
	permission_classes = [IsAuthenticated]

	def get_profile(self, request):
		if request.user.role != User.Role.PROFESSIONAL:
			return None
		return get_object_or_404(ProfessionalProfile, user=request.user)

	def get(self, request):
		profile = self.get_profile(request)
		if profile is None:
			return Response({'detail': 'Solo los profesionales pueden gestionar su disponibilidad.'}, status=403)
		from apps.visits.services import active_strike_count, URGENT_STRIKE_LIMIT
		return Response({
			'work_days': profile.work_days, 'work_start': profile.work_start,
			'work_end': profile.work_end, 'is_available': profile.is_available,
			'coverage_communes': profile.coverage_communes,
			'accepts_urgent': profile.accepts_urgent,
			'urgent_strikes': active_strike_count(profile),
			'urgent_strike_limit': URGENT_STRIKE_LIMIT,
			'urgent_suspended_until': profile.urgent_suspended_until if profile.is_urgent_suspended else None,
		})

	def patch(self, request):
		profile = self.get_profile(request)
		if profile is None:
			return Response({'detail': 'Solo los profesionales pueden gestionar su disponibilidad.'}, status=403)
		allowed = ('work_days', 'work_start', 'work_end', 'is_available', 'coverage_communes', 'accepts_urgent')
		if 'accepts_urgent' in request.data:
			accepts_urgent = request.data['accepts_urgent']
			if not isinstance(accepts_urgent, bool):
				return Response({'detail': 'accepts_urgent debe ser verdadero o falso.'}, status=400)
			if accepts_urgent and profile.is_urgent_suspended:
				return Response({
					'detail': (
						'Tu servicio en el apartado urgente está suspendido hasta el '
						f'{timezone.localtime(profile.urgent_suspended_until):%d-%m-%Y %H:%M} por acumular strikes.'
					),
				}, status=403)
			if accepts_urgent and profile.verification_status != ProfessionalProfile.VerificationStatus.APPROVED:
				return Response({'detail': 'Debes estar verificado para atender urgencias.'}, status=403)
		for field in allowed:
			if field in request.data:
				setattr(profile, field, request.data[field])
		changed_fields = [field for field in allowed if field in request.data]
		if 'latitude' in request.data or 'longitude' in request.data:
			if 'latitude' not in request.data or 'longitude' not in request.data:
				return Response({'detail': 'latitude y longitude deben enviarse juntas.'}, status=400)
			try:
				latitude = Decimal(str(request.data['latitude'])).quantize(Decimal('0.00001'))
				longitude = Decimal(str(request.data['longitude'])).quantize(Decimal('0.00001'))
			except (InvalidOperation, TypeError, ValueError):
				return Response({'detail': 'Las coordenadas deben ser numéricas.'}, status=400)
			if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
				return Response({'detail': 'Las coordenadas están fuera de rango.'}, status=400)
			profile.service_latitude = latitude
			profile.service_longitude = longitude
			changed_fields.extend(['service_latitude', 'service_longitude'])
		if changed_fields:
			profile.save(update_fields=changed_fields)
		return self.get(request)


class TradeListCreateView(APIView):
	permission_classes = [IsAuthenticated]

	def get_profile(self, request):
		if request.user.role != User.Role.PROFESSIONAL:
			return None
		return get_object_or_404(ProfessionalProfile, user=request.user)

	def get(self, request):
		profile = self.get_profile(request)
		if profile is None:
			return Response({'detail': 'Solo los profesionales pueden gestionar oficios.'}, status=403)
		return Response(TradeSerializer(profile.trades.all(), many=True).data)

	def post(self, request):
		profile = self.get_profile(request)
		if profile is None:
			return Response({'detail': 'Solo los profesionales pueden gestionar oficios.'}, status=403)
		serializer = TradeSerializer(data=request.data, context={'professional': profile})
		serializer.is_valid(raise_exception=True)
		return Response(TradeSerializer(serializer.save()).data, status=status.HTTP_201_CREATED)


class TradeDetailView(APIView):
	permission_classes = [IsAuthenticated]

	def get_object(self, request, pk):
		return get_object_or_404(ProfessionalTrade, pk=pk, professional__user=request.user)

	def patch(self, request, pk):
		trade = self.get_object(request, pk)
		serializer = TradeSerializer(trade, data=request.data, partial=True, context={'professional': trade.professional})
		serializer.is_valid(raise_exception=True)
		return Response(TradeSerializer(serializer.save()).data)

	def delete(self, request, pk):
		trade = self.get_object(request, pk)
		trade.is_active = False
		trade.save(update_fields=['is_active'])
		return Response(status=status.HTTP_204_NO_CONTENT)


class ProfessionalWorkPhotoListCreateView(APIView):
	permission_classes = [IsAuthenticated]
	parser_classes = [MultiPartParser, FormParser]

	def get_profile(self, request):
		if request.user.role != User.Role.PROFESSIONAL:
			raise PermissionDenied('Solo los profesionales pueden gestionar sus fotos de trabajos.')
		try:
			return request.user.professional_profile
		except ProfessionalProfile.DoesNotExist:
			raise NotFound('No se encontró el perfil profesional.')

	def get(self, request):
		profile = self.get_profile(request)
		photos = profile.work_photos.all()
		return Response(ProfessionalWorkPhotoSerializer(
			photos,
			many=True,
			context={'request': request},
		).data)

	def post(self, request):
		profile = self.get_profile(request)
		serializer = ProfessionalWorkPhotoSerializer(data=request.data, context={'request': request})
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			ProfessionalProfile.objects.select_for_update().get(pk=profile.pk)
			if profile.work_photos.count() >= 3:
				return Response(
					{'detail': 'Solo puedes subir hasta 3 fotos de trabajos realizados.'},
					status=status.HTTP_400_BAD_REQUEST,
				)
			photo = serializer.save(professional=profile)
		return Response(
			ProfessionalWorkPhotoSerializer(photo, context={'request': request}).data,
			status=status.HTTP_201_CREATED,
		)


class ProfessionalWorkPhotoDetailView(APIView):
	"""Una foto de trabajo del profesional: PUT/PATCH la reemplaza (campo «image»), DELETE la quita."""
	permission_classes = [IsAuthenticated]
	parser_classes = [MultiPartParser, FormParser]

	def get_object(self, request, pk):
		if request.user.role != User.Role.PROFESSIONAL:
			raise PermissionDenied('Solo los profesionales pueden gestionar sus fotos de trabajos.')
		return get_object_or_404(
			ProfessionalWorkPhoto,
			pk=pk,
			professional__user=request.user,
		)

	def put(self, request, pk):
		photo = self.get_object(request, pk)
		serializer = ProfessionalWorkPhotoSerializer(photo, data=request.data, context={'request': request})
		serializer.is_valid(raise_exception=True)
		previous = photo.image.name
		photo = serializer.save()
		if previous and previous != photo.image.name:
			photo.image.storage.delete(previous)
		return Response(ProfessionalWorkPhotoSerializer(photo, context={'request': request}).data)

	patch = put

	def delete(self, request, pk):
		photo = self.get_object(request, pk)
		photo.image.storage.delete(photo.image.name)
		photo.delete()
		return Response(status=status.HTTP_204_NO_CONTENT)
from django.shortcuts import render

# Create your views here.
