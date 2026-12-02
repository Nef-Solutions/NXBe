from datetime import datetime, timedelta
import re

from rest_framework import serializers
from django.db.models import Avg
from django.utils import timezone

from apps.authentication.models import ProfessionalProfile

from .models import (
    AfterSalesClaim,
    ContentProgress,
    Notification,
    ProfessionalContent,
    Rating,
    SupportTicket,
    SupportTicketMessage,
    UrgentStrike,
    VisitRequest,
)
from .services import (
    REGULAR_RESPONSE_WINDOW,
    URGENT_RESPONSE_WINDOW,
    expire_pending_requests,
)


class VisitRequestSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source='client.get_full_name', read_only=True)
    professional_name = serializers.CharField(source='professional.user.get_full_name', read_only=True)
    specialty_name = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    address = serializers.SerializerMethodField()
    contact_commune = serializers.SerializerMethodField()
    counterpart_photo = serializers.SerializerMethodField()

    class Meta:
        model = VisitRequest
        fields = ('id', 'client', 'client_name', 'professional', 'professional_name', 'trade', 'specialty', 'specialty_name',
                  'category_name', 'problem_description', 'tentative_schedule', 'visit_date', 'visit_time',
                  'commune', 'home_zone', 'visit_address', 'status', 'is_urgent', 'rejection_reason', 'cancelled_by',
                  'cancel_reason', 'client_confirmed_at', 'professional_confirmed_at', 'completed_at', 'expires_at',
                  'phone', 'address', 'contact_commune', 'counterpart_photo', 'created_at')
        read_only_fields = ('id', 'client', 'status', 'rejection_reason', 'cancelled_by', 'cancel_reason',
                            'client_confirmed_at', 'professional_confirmed_at', 'completed_at', 'expires_at', 'created_at')

    def get_specialty_name(self, obj):
        return obj.specialty.name if obj.specialty_id else None

    def get_category_name(self, obj):
        if obj.trade_id:
            return obj.trade.category.name
        return obj.specialty.category.name if obj.specialty_id else None

    def _contact_allowed(self, obj):
        request_user = self.context['request'].user
        return (
            request_user in (obj.client, obj.professional.user)
            and obj.status in (
                VisitRequest.Status.ACCEPTED,
                VisitRequest.Status.PROFESSIONAL_FINISHED,
                VisitRequest.Status.COMPLETED,
            )
        )

    def get_phone(self, obj):
        if not self._contact_allowed(obj):
            return None
        user = obj.professional.user if self.context['request'].user == obj.client else obj.client
        return user.phone

    def get_address(self, obj):
        if not self._contact_allowed(obj):
            return None
        user = obj.professional.user if self.context['request'].user == obj.client else obj.client
        return user.address if self.context['request'].user in (obj.client, obj.professional.user) else None

    def get_contact_commune(self, obj):
        if not self._contact_allowed(obj):
            return None
        user = obj.professional.user if self.context['request'].user == obj.client else obj.client
        return user.commune

    def get_counterpart_photo(self, obj):
        """Foto personal de la otra parte (el profesional ve la del cliente y viceversa)."""
        request = self.context.get('request')
        if not request or request.user not in (obj.client, obj.professional.user):
            return None
        user = obj.professional.user if request.user == obj.client else obj.client
        if not user.profile_photo:
            return None
        return request.build_absolute_uri(user.profile_photo.url)

    @staticmethod
    def _day_matches(visit_date, work_days):
        english_days = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
        spanish_days = ('lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo')
        day_index = visit_date.weekday()
        configured = {str(day).strip().lower() for day in (work_days or [])}
        return (
            english_days[day_index] in configured
            or spanish_days[day_index] in configured
            or str(day_index) in configured
            or str(day_index + 1) in configured
        )

    @staticmethod
    def _time_bounds(value):
        if not value:
            return None, None
        parts = re.split(r'\s*(?:-|–|—|a)\s*', str(value), maxsplit=1, flags=re.IGNORECASE)
        try:
            start = datetime.strptime(parts[0].strip(), '%H:%M').time()
            end = datetime.strptime(parts[-1].strip(), '%H:%M').time()
        except ValueError:
            raise serializers.ValidationError({'visit_time': 'La hora debe usar HH:MM o HH:MM - HH:MM.'})
        return start, end

    def validate(self, attrs):
        request = self.context['request']
        expire_pending_requests()
        professional = attrs['professional']
        specialty = attrs.get('specialty')
        trade = attrs.get('trade')
        is_urgent = bool(attrs.get('is_urgent'))
        if request.user.role != request.user.Role.CLIENT:
            raise serializers.ValidationError('Solo un cliente puede solicitar una visita.')
        if not request.user.has_active_subscription:
            raise serializers.ValidationError(
                'Necesitas una suscripción mensual vigente para solicitar visitas.'
            )
        if professional.user.account_status != professional.user.AccountStatus.ACTIVE:
            raise serializers.ValidationError('El profesional no está disponible.')
        if professional.verification_status != ProfessionalProfile.VerificationStatus.APPROVED:
            raise serializers.ValidationError('El profesional no está verificado.')
        if is_urgent and not professional.offers_urgent:
            raise serializers.ValidationError('El profesional no está disponible en el apartado urgente.')
        if specialty and not specialty.professionals.filter(pk=professional.pk).exists():
            raise serializers.ValidationError({'specialty': 'La especialidad no pertenece al profesional seleccionado.'})
        if trade:
            if trade.professional_id != professional.pk or not trade.is_active:
                raise serializers.ValidationError({'trade': 'El oficio no está activo para el profesional seleccionado.'})
            if specialty and specialty.category_id != trade.category_id:
                raise serializers.ValidationError({'specialty': 'La especialidad debe pertenecer al oficio seleccionado.'})
        elif specialty:
            trade = professional.trades.filter(
                category_id=specialty.category_id,
                is_active=True,
            ).first()
            attrs['trade'] = trade
        else:
            raise serializers.ValidationError({'trade': 'Debes indicar el oficio o una especialidad.'})
        if attrs.get('visit_date') and attrs['visit_date'] < timezone.localdate():
            raise serializers.ValidationError({'visit_date': 'La fecha no puede estar en el pasado.'})
        if is_urgent:
            # Las urgencias se atienden lo antes posible, fuera de la agenda habitual.
            if not attrs.get('visit_date'):
                attrs['visit_date'] = timezone.localdate()
            if not attrs.get('visit_time'):
                attrs['visit_time'] = 'Urgente'
            return self._validate_common(attrs, request, professional)
        if not attrs.get('visit_date'):
            raise serializers.ValidationError({'visit_date': 'La fecha de visita es obligatoria.'})
        if not attrs.get('visit_time'):
            raise serializers.ValidationError({'visit_time': 'La hora de visita es obligatoria.'})
        if not self._day_matches(attrs['visit_date'], professional.work_days):
            raise serializers.ValidationError({'visit_date': 'La solicitud está fuera de los días de atención del profesional.'})
        if professional.work_start is None or professional.work_end is None:
            raise serializers.ValidationError({'visit_time': 'El profesional no tiene un horario de atención configurado.'})
        start, end = self._time_bounds(attrs['visit_time'])
        if end <= start or start < professional.work_start or end > professional.work_end:
            raise serializers.ValidationError({'visit_time': 'La solicitud está fuera del horario de atención del profesional.'})
        return self._validate_common(attrs, request, professional)

    def _validate_common(self, attrs, request, professional):
        if VisitRequest.objects.filter(client=request.user, professional=professional, status=VisitRequest.Status.PENDING).exists():
            raise serializers.ValidationError('Ya tienes una solicitud pendiente para este profesional.')
        if not professional.is_available:
            raise serializers.ValidationError('El profesional no está disponible.')
        if attrs.get('commune') and professional.coverage_communes and attrs['commune'] not in professional.coverage_communes:
            raise serializers.ValidationError({'commune': 'La comuna está fuera de la cobertura del profesional.'})
        return attrs

    def create(self, validated_data):
        request = VisitRequest.objects.create(client=self.context['request'].user, **validated_data)
        window = URGENT_RESPONSE_WINDOW if request.is_urgent else REGULAR_RESPONSE_WINDOW
        request.expires_at = request.created_at + window
        request.save(update_fields=['expires_at'])
        return request


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class RatingSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    category = serializers.SerializerMethodField()

    class Meta:
        model = Rating
        fields = (
            'id', 'visit', 'quality', 'punctuality', 'treatment', 'comment',
            'created_at', 'author', 'target', 'trade', 'author_name', 'category',
            'is_visible', 'is_reported',
        )
        read_only_fields = ('id', 'created_at', 'author', 'target', 'trade', 'author_name', 'category', 'is_visible', 'is_reported')
        extra_kwargs = {
            'comment': {
                'required': True,
                'allow_blank': False,
                'max_length': 1000,
                'error_messages': {
                    'required': 'El comentario es obligatorio.',
                    'blank': 'El comentario es obligatorio.',
                },
            },
        }

    def validate_comment(self, value):
        value = (value or '').strip()
        if not value:
            raise serializers.ValidationError('El comentario es obligatorio.')
        return value

    def get_author_name(self, obj):
        return f'{obj.author.first_name} {obj.author.last_name[:1]}.'.strip()

    def get_category(self, obj):
        return obj.trade.category.name if obj.trade_id else None

    def validate_visit(self, visit):
        if visit.status != VisitRequest.Status.COMPLETED:
            raise serializers.ValidationError('El servicio debe estar completado.')
        if not visit.completed_at or timezone.now() > visit.completed_at + timedelta(days=30):
            raise serializers.ValidationError('El plazo para calificar este servicio expiró.')
        return visit

    def validate(self, attrs):
        visit = attrs.get('visit')
        author = self.context['request'].user
        if visit and author not in (visit.client, visit.professional.user):
            raise serializers.ValidationError({'visit': 'No puedes calificar este servicio.'})
        if visit and Rating.objects.filter(visit=visit, author=author).exists():
            raise serializers.ValidationError({'visit': 'Este servicio ya fue calificado por este usuario.'})
        return attrs

    def create(self, validated_data):
        visit = validated_data['visit']
        author = self.context['request'].user
        target = visit.professional.user if author == visit.client else visit.client
        trade = None
        if target == visit.professional.user:
            trade = visit.trade
            if trade is None and visit.specialty_id:
                trade = visit.professional.trades.filter(
                    category_id=visit.specialty.category_id,
                    is_active=True,
                ).first()
        rating = Rating.objects.create(
            author=author,
            target=target,
            trade=trade,
            **validated_data,
        )
        if target == visit.professional.user:
            scores = Rating.objects.filter(target=target, trade__isnull=False, is_visible=True).aggregate(
                quality=Avg('quality'),
                punctuality=Avg('punctuality'),
                treatment=Avg('treatment'),
            )
            average = sum(value or 0 for value in scores.values()) / 3
            visit.professional.rating_avg = average
            visit.professional.save(update_fields=['rating_avg'])
        return rating


class AdminRatingSerializer(RatingSerializer):
    """Calificación vista por el administrador: nombre completo, rol y estado de cuenta de quien
    escribe y de quien recibe, y alertas de moderación (términos ofensivos y trato bajo)."""

    author_full_name = serializers.CharField(source='author.get_full_name', read_only=True)
    author_email = serializers.EmailField(source='author.email', read_only=True)
    author_role = serializers.CharField(source='author.role', read_only=True)
    author_account_status = serializers.CharField(source='author.account_status', read_only=True)
    target_full_name = serializers.CharField(source='target.get_full_name', read_only=True)
    target_email = serializers.EmailField(source='target.email', read_only=True)
    target_role = serializers.CharField(source='target.role', read_only=True)
    flagged_terms = serializers.SerializerMethodField()
    low_treatment = serializers.SerializerMethodField()

    class Meta(RatingSerializer.Meta):
        extra = (
            'report_reason', 'author_full_name', 'author_email', 'author_role', 'author_account_status',
            'target_full_name', 'target_email', 'target_role', 'flagged_terms', 'low_treatment',
        )
        fields = RatingSerializer.Meta.fields + extra
        read_only_fields = RatingSerializer.Meta.read_only_fields + extra

    def get_flagged_terms(self, obj):
        from .moderation import flagged_terms
        return flagged_terms(obj.comment)

    def get_low_treatment(self, obj):
        from .moderation import LOW_TREATMENT
        return obj.treatment <= LOW_TREATMENT


class ClaimSerializer(serializers.ModelSerializer):
    class Meta:
        model = AfterSalesClaim
        fields = ('id', 'visit', 'description', 'professional_response', 'admin_message', 'admin_resolution', 'status', 'created_at', 'resolved_at')
        read_only_fields = ('id', 'professional_response', 'admin_message', 'admin_resolution', 'status', 'created_at', 'resolved_at')

    def validate_visit(self, visit):
        if visit.status != VisitRequest.Status.COMPLETED:
            raise serializers.ValidationError('Solo se puede reclamar un servicio completado.')
        if visit.client_id != self.context['request'].user.id:
            raise serializers.ValidationError('Solo el cliente del servicio puede reclamarlo.')
        return visit

    def create(self, validated_data):
        return AfterSalesClaim.objects.create(client=self.context['request'].user, **validated_data)


class TicketSerializer(serializers.ModelSerializer):
    """Ticket de soporte. Puede ir ligado a una solicitud (visit) o ser general: una consulta,
    un problema de cuenta o el pedido de agregar un oficio que no está en el catálogo."""

    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    user_email = serializers.EmailField(source='user.email', read_only=True)
    user_role = serializers.CharField(source='user.role', read_only=True)
    category_label = serializers.CharField(source='get_category_display', read_only=True)

    class Meta:
        model = SupportTicket
        fields = (
            'id', 'visit', 'category', 'category_label', 'subject', 'description', 'response', 'status',
            'user_name', 'user_email', 'user_role', 'created_at', 'updated_at',
        )
        read_only_fields = ('id', 'response', 'status', 'created_at', 'updated_at')
        extra_kwargs = {
            'description': {'max_length': 500},
            'visit': {'required': False, 'allow_null': True},
            'category': {'required': False},
        }

    def validate_category(self, value):
        if value == SupportTicket.Category.APPEAL:
            raise serializers.ValidationError('Las apelaciones se envían desde «Urgencias».')
        return value

    def validate(self, attrs):
        if attrs.get('category') == SupportTicket.Category.REQUEST and not attrs.get('visit'):
            raise serializers.ValidationError({'visit': 'Indica la solicitud del problema.'})
        return attrs

    def create(self, validated_data):
        user = self.context['request'].user
        visit = validated_data.get('visit')
        if visit and visit.client_id != user.id and visit.professional.user_id != user.id:
            raise serializers.ValidationError({'visit': 'La solicitud no pertenece al usuario.'})
        if visit and 'category' not in validated_data:
            validated_data['category'] = SupportTicket.Category.REQUEST
        ticket = SupportTicket.objects.create(user=user, **validated_data)
        # El primer mensaje del hilo es la descripción, así el hilo de la conversación queda completo
        SupportTicketMessage.objects.create(ticket=ticket, sender=user, body=ticket.description)
        return ticket


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ('id', 'title', 'message', 'related_visit', 'is_read', 'created_at')
        read_only_fields = fields


class ContentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfessionalContent
        fields = ('id', 'title', 'description', 'module', 'url', 'is_external', 'order')
        read_only_fields = fields


class AdminContentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfessionalContent
        fields = ('id', 'title', 'description', 'module', 'url', 'is_external', 'is_visible', 'order')
        read_only_fields = ('id',)


class ContentProgressSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContentProgress
        fields = ('id', 'content', 'completed_at')
        read_only_fields = ('id', 'completed_at')


class SupportTicketMessageSerializer(serializers.ModelSerializer):
    body = serializers.CharField(max_length=2000)

    sender_role = serializers.CharField(source='sender.role', read_only=True)

    class Meta:
        model = SupportTicketMessage
        fields = ('id', 'sender', 'sender_role', 'body', 'created_at')
        read_only_fields = ('id', 'sender', 'sender_role', 'created_at')


class RatingReportSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, trim_whitespace=True)


class UrgentStrikeSerializer(serializers.ModelSerializer):
    professional_name = serializers.CharField(source='professional.user.get_full_name', read_only=True)
    appeal_ticket_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = UrgentStrike
        fields = (
            'id', 'professional', 'professional_name', 'visit', 'reason', 'status',
            'suspension_until', 'appeal_status', 'appeal_ticket_id', 'revoke_reason',
            'revoked_at', 'created_by', 'created_at',
        )
        read_only_fields = fields


class AdminStrikeCreateSerializer(serializers.Serializer):
    professional = serializers.PrimaryKeyRelatedField(queryset=ProfessionalProfile.objects.all())
    reason = serializers.CharField(max_length=500, trim_whitespace=True)


class StrikeReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500, trim_whitespace=True)


class StrikeAppealSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=500, trim_whitespace=True)
