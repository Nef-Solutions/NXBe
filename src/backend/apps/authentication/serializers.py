from datetime import timedelta

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from django.core.validators import EmailValidator
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers
from rest_framework.exceptions import APIException, AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import User, ProfessionalProfile, VerificationCaseMessage

MAX_ID_CARD_SIZE = 5 * 1024 * 1024
MAX_ID_CARD_PDF_SIZE = 10 * 1024 * 1024
MAX_ID_CARD_PIXELS = 25_000_000


class AccountLocked(APIException):
    status_code = 429
    default_detail = 'La cuenta está temporalmente bloqueada.'
    default_code = 'account_locked'
from .validators import MAX_PUBLIC_UPLOAD_SIZE, sanitize_person_name, uploaded_file_error, validate_rut_chileno


class RegistrationSerializer(serializers.ModelSerializer):
    username = serializers.CharField(required=False)
    password = serializers.CharField(write_only=True, min_length=8)
    privacy_policy_accepted = serializers.BooleanField(write_only=True)
    privacy_policy_version = serializers.CharField(write_only=True, max_length=30)
    professional_profile = serializers.DictField(write_only=True, required=False)

    class Meta:
        model = User
        fields = (
            'email', 'username', 'first_name', 'last_name', 'phone', 'rut',
            'address', 'commune', 'role', 'password', 'privacy_policy_accepted',
            'privacy_policy_version', 'professional_profile',
        )

    def validate_rut(self, value):
        return validate_rut_chileno(value)

    def validate_first_name(self, value):
        try:
            return sanitize_person_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages)

    def validate_last_name(self, value):
        try:
            return sanitize_person_name(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages)

    def validate(self, attrs):
        if not attrs.pop('privacy_policy_accepted', False):
            raise serializers.ValidationError({'privacy_policy_accepted': 'Debe aceptar la política de privacidad y los términos de uso.'})
        if not attrs.get('privacy_policy_version'):
            raise serializers.ValidationError({'privacy_policy_version': 'Debe indicar la versión aceptada.'})
        if attrs.get('role') not in (User.Role.CLIENT, User.Role.PROFESSIONAL):
            raise serializers.ValidationError({'role': 'El rol de registro no es válido.'})
        professional_data = attrs.get('professional_profile') or {}
        if attrs.get('role') == User.Role.PROFESSIONAL and not attrs.get('professional_profile'):
            raise serializers.ValidationError({'professional_profile': 'Los datos profesionales son obligatorios.'})
        if attrs.get('role') == User.Role.PROFESSIONAL:
            coverage = professional_data.get('coverage_communes')
            categories = professional_data.get('categories', professional_data.get('trades', []))
            if coverage is not None and not isinstance(coverage, list):
                raise serializers.ValidationError({'professional_profile': {'coverage_communes': 'Debe ser una lista de comunas.'}})
            if not isinstance(categories, list) or not categories:
                raise serializers.ValidationError({'professional_profile': {'categories': 'Debe indicar al menos un oficio.'}})
            from apps.catalog.models import Specialty, TradeCategory
            category_ids = []
            for index, category_data in enumerate(categories):
                category_value = category_data.get('category') if isinstance(category_data, dict) else category_data
                category = None
                try:
                    category = TradeCategory.objects.filter(pk=int(category_value), is_active=True).first()
                except (TypeError, ValueError):
                    if isinstance(category_value, str):
                        category = TradeCategory.objects.filter(
                            name__iexact=category_value.strip(),
                            is_active=True,
                        ).first()
                if category is None:
                    raise serializers.ValidationError({
                        'professional_profile': {
                            'categories': {index: 'El oficio no existe o está inactivo.'}
                        }
                    })
                category_ids.append(category.pk)
                specialty_ids = category_data.get('specialties', []) if isinstance(category_data, dict) else []
                if not isinstance(specialty_ids, list):
                    specialty_ids = None
                try:
                    specialty_ids = [int(specialty_id) for specialty_id in specialty_ids] if specialty_ids is not None else None
                except (TypeError, ValueError):
                    specialty_ids = None
                if specialty_ids is None or Specialty.objects.filter(
                    pk__in=specialty_ids,
                    category=category,
                ).count() != len(set(specialty_ids)):
                    raise serializers.ValidationError({
                        'professional_profile': {
                            'categories': {index: 'Hay especialidades inválidas para este oficio.'}
                        }
                    })
            global_specialties = professional_data.get('specialties', [])
            if not isinstance(global_specialties, list):
                global_specialties = None
            try:
                global_specialty_ids = (
                    [int(specialty_id) for specialty_id in global_specialties]
                    if global_specialties is not None
                    else None
                )
            except (TypeError, ValueError):
                global_specialty_ids = None
            if global_specialty_ids is None or Specialty.objects.filter(
                pk__in=global_specialty_ids,
                category_id__in=category_ids,
            ).count() != len(set(global_specialty_ids)):
                raise serializers.ValidationError({
                    'professional_profile': {
                        'specialties': 'Hay especialidades inválidas para los oficios seleccionados.'
                    }
                })
        if not attrs.get('rut'):
            raise serializers.ValidationError({'rut': 'El RUT es obligatorio.'})
        password = attrs.get('password')
        try:
            validate_password(password)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'password': error.messages})
        if attrs.get('role') == User.Role.PROFESSIONAL and not attrs.get('address'):
            raise serializers.ValidationError({'address': 'La dirección es obligatoria para profesionales.'})
        return attrs

    def create(self, validated_data):
        professional_data = validated_data.pop('professional_profile', None)
        privacy_version = validated_data.pop('privacy_policy_version')
        password = validated_data.pop('password')
        validated_data['username'] = validated_data.get('username') or validated_data['email']
        validated_data['contact_preference'] = (
            professional_data.get('contact_preference', '')
            if professional_data
            else ''
        )
        user = User(**validated_data)
        user.accept_privacy_policy(privacy_version)
        user.set_password(password)
        user.save()
        if user.role == User.Role.PROFESSIONAL:
            profile_fields = {
                'id_card_front', 'id_card_back', 'visit_fee', 'bio', 'headline',
                'contact_preference', 'certifications', 'work_days', 'work_start',
                'work_end', 'is_available', 'coverage_communes',
                'service_latitude', 'service_longitude',
            }
            profile_data = {key: value for key, value in professional_data.items() if key in profile_fields}
            categories = professional_data.get('categories', professional_data.get('trades', []))
            profile = ProfessionalProfile.objects.create(user=user, rut=user.rut, **profile_data)
            from apps.catalog.models import ProfessionalTrade, Specialty, TradeCategory
            for category_data in categories:
                category_id = category_data.get('category') if isinstance(category_data, dict) else category_data
                try:
                    category = TradeCategory.objects.get(pk=int(category_id), is_active=True)
                except (TypeError, ValueError, TradeCategory.DoesNotExist):
                    category = TradeCategory.objects.get(
                        name__iexact=str(category_id).strip(),
                        is_active=True,
                    )
                trade = ProfessionalTrade.objects.create(
                    professional=profile, category=category,
                    years_experience=category_data.get('years_experience', 0) if isinstance(category_data, dict) else 0,
                    description=category_data.get('description', '') if isinstance(category_data, dict) else '',
                )
                selected = (
                    category_data.get('specialties', [])
                    if isinstance(category_data, dict)
                    else professional_data.get('specialties', [])
                )
                profile.specialties.add(*Specialty.objects.filter(pk__in=selected, category=category))
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user_model = get_user_model()
        user_record = user_model.objects.filter(email__iexact=attrs['email']).first()
        if user_record and user_record.locked_until and user_record.locked_until > timezone.now():
            retry_after = max(1, int((user_record.locked_until - timezone.now()).total_seconds()))
            raise AccountLocked({'detail': 'La cuenta está temporalmente bloqueada.', 'retry_after': retry_after})
        if user_record and user_record.account_status != user_model.AccountStatus.ACTIVE:
            raise serializers.ValidationError('Credenciales inválidas.')
        user = authenticate(email=attrs['email'], password=attrs['password'])
        if not user or not user.is_active:
            if user_record:
                user_record.failed_login_attempts += 1
                if user_record.failed_login_attempts >= 3:
                    user_record.locked_until = timezone.now() + timedelta(minutes=5)
                user_record.save(update_fields=['failed_login_attempts', 'locked_until'])
            raise serializers.ValidationError('Credenciales inválidas.')
        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=['failed_login_attempts', 'locked_until'])
        attrs['user'] = user
        return attrs


class OverolTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        user_model = get_user_model()
        email = attrs.get(user_model.USERNAME_FIELD)
        user_record = user_model.objects.filter(email__iexact=email).first()
        if user_record and user_record.locked_until and user_record.locked_until > timezone.now():
            retry_after = max(1, int((user_record.locked_until - timezone.now()).total_seconds()))
            raise AccountLocked({'detail': 'La cuenta está temporalmente bloqueada.', 'retry_after': retry_after})
        if user_record and user_record.account_status != user_model.AccountStatus.ACTIVE:
            raise AuthenticationFailed('Credenciales inválidas.')
        try:
            data = super().validate(attrs)
        except AuthenticationFailed:
            if user_record:
                user_record.failed_login_attempts += 1
                if user_record.failed_login_attempts >= 3:
                    user_record.locked_until = timezone.now() + timedelta(minutes=5)
                user_record.save(update_fields=['failed_login_attempts', 'locked_until'])
            raise
        self.user.failed_login_attempts = 0
        self.user.locked_until = None
        self.user.save(update_fields=['failed_login_attempts', 'locked_until'])
        return data


class ProfileSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(read_only=True)
    professional_profile_id = serializers.SerializerMethodField()
    verification_status = serializers.SerializerMethodField()
    client_rating_avg = serializers.SerializerMethodField()
    request_count = serializers.SerializerMethodField()
    completed_services_count = serializers.SerializerMethodField()
    rating_count = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ('id', 'email', 'username', 'first_name', 'last_name', 'phone', 'rut', 'address', 'commune', 'role',
                  'profile_photo', 'bio', 'headline', 'visit_fee', 'contact_preference', 'certifications',
                  'professional_profile_id', 'verification_status', 'client_rating_avg', 'request_count',
                  'completed_services_count', 'rating_count')
        read_only_fields = ('email', 'username', 'first_name', 'last_name', 'rut', 'role')

    bio = serializers.CharField(source='professional_profile.bio', max_length=500, required=False)
    headline = serializers.CharField(source='professional_profile.headline', required=False)
    visit_fee = serializers.DecimalField(source='professional_profile.visit_fee', max_digits=10, decimal_places=0, required=False)
    contact_preference = serializers.CharField(max_length=30, required=False)
    certifications = serializers.FileField(source='professional_profile.certifications', required=False)

    def get_professional_profile_id(self, obj):
        return getattr(getattr(obj, 'professional_profile', None), 'id', None)

    def get_verification_status(self, obj):
        return getattr(getattr(obj, 'professional_profile', None), 'verification_status', None)

    def get_client_rating_avg(self, obj):
        from django.db.models import Avg
        value = obj.ratings_received.filter(target=obj, author__role=User.Role.PROFESSIONAL).aggregate(value=Avg('quality'))['value']
        return value

    def get_request_count(self, obj):
        return obj.visit_requests.count() if obj.role == User.Role.CLIENT else 0

    def get_completed_services_count(self, obj):
        from apps.visits.models import VisitRequest
        if obj.role != User.Role.CLIENT:
            return 0
        return obj.visit_requests.filter(status=VisitRequest.Status.COMPLETED).count()

    def get_rating_count(self, obj):
        return obj.ratings_given.count() if obj.role == User.Role.CLIENT else 0

    def validate(self, attrs):
        professional_fields = {'bio', 'headline', 'visit_fee', 'certifications'}
        profile_fields = professional_fields.intersection(attrs.get('professional_profile', {}))
        role = self.instance.role if self.instance else attrs.get('role')
        if profile_fields and role != User.Role.PROFESSIONAL:
            raise serializers.ValidationError({
                field: 'Este campo solo está disponible para profesionales.'
                for field in profile_fields
            })
        return attrs

    def update(self, instance, validated_data):
        profile_data = validated_data.pop('professional_profile', {})
        for field, value in validated_data.items():
            setattr(instance, field, value)
        if validated_data:
            instance.save(update_fields=list(validated_data))
        if profile_data:
            profile = instance.professional_profile
            for field, value in profile_data.items():
                setattr(profile, field, value)
            profile.save(update_fields=list(profile_data))
        return instance

    def validate_profile_photo(self, value):
        if value:
            error = uploaded_file_error(value, {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'})
            if error:
                raise serializers.ValidationError(error)
        return value

    def validate_visit_fee(self, value):
        if value is None:
            return value
        if value < 0:
            raise serializers.ValidationError('La tarifa de visita no puede ser negativa.')
        if value > ProfessionalProfile.MAX_VISIT_FEE:
            raise serializers.ValidationError(
                f'La tarifa de visita no puede superar ${ProfessionalProfile.MAX_VISIT_FEE:,} CLP.'.replace(',', '.')
            )
        return value


class ProfilePhotoSerializer(serializers.Serializer):
    """Foto personal del usuario (cliente o profesional): JPG o PNG de hasta 5 MB."""

    photo = serializers.FileField()

    def validate_photo(self, value):
        error = uploaded_file_error(value, {'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'})
        if error:
            raise serializers.ValidationError(
                'La foto debe ser JPG o PNG y no superar 5 MB. ' + error
            )
        return value

    def validate_certifications(self, value):
        if value:
            error = uploaded_file_error(
                value,
                {'pdf': 'PDF', 'jpg': 'JPEG', 'jpeg': 'JPEG', 'png': 'PNG'},
                max_size=MAX_PUBLIC_UPLOAD_SIZE,
            )
            if error:
                raise serializers.ValidationError(error)
        return value


class AdminAccountSerializer(serializers.ModelSerializer):
    professional_profile_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            'id', 'email', 'username', 'first_name', 'last_name', 'phone',
            'rut', 'role', 'account_status', 'date_joined', 'last_login',
            'subscription_expires_at', 'professional_profile_id',
        )
        read_only_fields = fields

    def get_professional_profile_id(self, obj):
        return getattr(getattr(obj, 'professional_profile', None), 'id', None)


class PendingVerificationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    first_name = serializers.CharField(source='user.first_name', read_only=True)
    last_name = serializers.CharField(source='user.last_name', read_only=True)
    phone = serializers.CharField(source='user.phone', read_only=True)
    address = serializers.CharField(source='user.address', read_only=True)
    commune = serializers.CharField(source='user.commune', read_only=True)
    has_id_card_front = serializers.SerializerMethodField()
    has_id_card_back = serializers.SerializerMethodField()
    trades = serializers.SerializerMethodField()
    unread_messages = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(source='user.date_joined', read_only=True)

    class Meta:
        model = ProfessionalProfile
        fields = (
            'id', 'email', 'first_name', 'last_name', 'phone', 'address',
            'commune', 'rut', 'bio', 'headline', 'coverage_communes',
            'verification_status', 'has_id_card_front', 'has_id_card_back', 'trades',
            'unread_messages', 'created_at',
        )

    def get_unread_messages(self, obj):
        return obj.thread_messages.filter(
            sender__role=User.Role.PROFESSIONAL,
            read_at__isnull=True,
        ).count()

    def get_has_id_card_front(self, obj):
        return bool(obj.id_card_front)

    def get_has_id_card_back(self, obj):
        return bool(obj.id_card_back)

    def get_trades(self, obj):
        request = self.context.get('request')
        return [
            {
                'id': trade.pk,
                'category_id': trade.category_id,
                'category': trade.category.name,
                'years_experience': trade.years_experience,
                'description': trade.description,
                'certification': (
                    request.build_absolute_uri(trade.certification.url)
                    if trade.certification and request
                    else trade.certification.url if trade.certification else None
                ),
                'specialties': list(
                    obj.specialties.filter(category=trade.category).values_list('name', flat=True)
                ),
            }
            for trade in obj.trades.filter(is_active=True).select_related('category')
        ]


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8)

    def validate(self, attrs):
        user = self.context['request'].user
        if not user.check_password(attrs['current_password']):
            raise serializers.ValidationError({'current_password': 'La contraseña actual no es correcta.'})
        try:
            validate_password(attrs['new_password'], user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'new_password': error.messages})
        return attrs


class VerificationCaseMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = VerificationCaseMessage
        fields = ('id', 'professional', 'message', 'admin_response', 'admin_read_at', 'resolved_at', 'created_at')
        read_only_fields = ('id', 'professional', 'admin_response', 'admin_read_at', 'resolved_at', 'created_at')


class VerificationThreadMessageSerializer(serializers.ModelSerializer):
    sender_role = serializers.CharField(source='sender.role', read_only=True)

    class Meta:
        from .models import VerificationThreadMessage
        model = VerificationThreadMessage
        fields = ('id', 'professional', 'sender', 'sender_role', 'body', 'read_at', 'created_at')
        read_only_fields = ('id', 'professional', 'sender', 'sender_role', 'read_at', 'created_at')


class VerificationDocumentsSerializer(serializers.Serializer):
    id_card_front = serializers.FileField(required=False)
    id_card_back = serializers.FileField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                'Envía al menos uno de los archivos id_card_front o id_card_back.'
            )

        for field_name, upload in attrs.items():
            extension = upload.name.rsplit('.', 1)[-1].lower() if '.' in upload.name else ''
            if extension == 'pdf':
                if upload.size > MAX_ID_CARD_PDF_SIZE:
                    raise serializers.ValidationError({
                        field_name: 'El PDF no puede superar 10 MB.'
                    })
                upload.seek(0)
                header = upload.read(1024)
                upload.seek(max(0, upload.size - 2048))
                trailer = upload.read()
                upload.seek(0)
                if b'%PDF-' not in header or b'%%EOF' not in trailer:
                    raise serializers.ValidationError({
                        field_name: 'El archivo no es un PDF válido.'
                    })
                continue

            if upload.size > MAX_ID_CARD_SIZE:
                raise serializers.ValidationError({
                    field_name: 'La imagen no puede superar 5 MB.'
                })
            try:
                upload.seek(0)
                with Image.open(upload) as image:
                    image_format = image.format
                    width, height = image.size
                    if width * height > MAX_ID_CARD_PIXELS:
                        raise serializers.ValidationError({
                            field_name: 'La imagen supera la resolución permitida.'
                        })
                    image.verify()
            except (
                OSError,
                UnidentifiedImageError,
                ValueError,
                Image.DecompressionBombError,
            ):
                raise serializers.ValidationError({
                    field_name: 'El archivo debe ser una imagen JPEG o PNG válida.'
                })
            finally:
                upload.seek(0)

            valid_extensions = {'JPEG': {'jpg', 'jpeg'}, 'PNG': {'png'}}
            if image_format not in valid_extensions or extension not in valid_extensions[image_format]:
                raise serializers.ValidationError({
                    field_name: 'El archivo debe ser JPEG (.jpg/.jpeg), PNG (.png) o PDF (.pdf).'
                })
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(validators=[EmailValidator()])


class PasswordResetConfirmSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code = serializers.RegexField(r'^\d{6}$')
    new_password = serializers.CharField(write_only=True, min_length=8)