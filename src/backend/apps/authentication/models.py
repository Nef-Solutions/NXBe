from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone
from .validators import sanitize_person_name, validate_rut_chileno
from .storage import private_verification_storage


class OverolUserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('El correo electrónico es obligatorio.')
        email = self.normalize_email(email)
        extra_fields.setdefault('username', email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', User.Role.ADMIN)
        if extra_fields.get('is_staff') is not True:
            raise ValueError('Un superusuario debe tener is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Un superusuario debe tener is_superuser=True.')
        if extra_fields.get('role') != User.Role.ADMIN:
            raise ValueError('Un superusuario debe tener rol ADMIN.')
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        CLIENT = 'CLIENT', 'Cliente'
        PROFESSIONAL = 'PROFESSIONAL', 'Profesional'
        ADMIN = 'ADMIN', 'Administrador'

    class AccountStatus(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Activa'
        SUSPENDED = 'SUSPENDED', 'Suspendida'
        BLOCKED = 'BLOCKED', 'Bloqueada'
        DEACTIVATED = 'DEACTIVATED', 'Dada de baja'

    email = models.EmailField('Correo electrónico', unique=True)
    role = models.CharField('Rol', max_length=20, choices=Role.choices, default=Role.CLIENT)
    phone = models.CharField('Teléfono', max_length=20, blank=True)
    rut = models.CharField('RUT', max_length=12, unique=True, null=True, blank=True)
    address = models.CharField('Dirección', max_length=255, blank=True)
    commune = models.CharField('Comuna', max_length=120, blank=True)
    privacy_policy_accepted_at = models.DateTimeField(null=True, blank=True)
    privacy_policy_version = models.CharField(max_length=30, blank=True)
    account_status = models.CharField(max_length=20, choices=AccountStatus.choices, default=AccountStatus.ACTIVE)
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    profile_photo = models.ImageField(upload_to='profiles/', blank=True)
    contact_preference = models.CharField(max_length=30, blank=True)
    subscription_expires_at = models.DateTimeField('Suscripción vigente hasta', null=True, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']
    objects = OverolUserManager()

    class Meta:
        verbose_name = 'Usuario'
        verbose_name_plural = 'Usuarios'

    def clean(self):
        super().clean()
        if self.first_name:
            self.first_name = sanitize_person_name(self.first_name)
        if self.last_name:
            self.last_name = sanitize_person_name(self.last_name)
        if self.rut:
            self.rut = validate_rut_chileno(self.rut)

    @property
    def has_active_subscription(self):
        return bool(self.subscription_expires_at and self.subscription_expires_at > timezone.now())

    def accept_privacy_policy(self, version):
        self.privacy_policy_accepted_at = timezone.now()
        self.privacy_policy_version = version

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.get_full_name()} ({self.email}) [{self.role}]"


class ProfessionalProfile(models.Model):
    class VerificationStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pendiente'
        APPROVED = 'APPROVED', 'Aprobado'
        REJECTED = 'REJECTED', 'Rechazado'

    user = models.OneToOneField(
        User, 
        on_delete=models.CASCADE, 
        related_name='professional_profile'
    )
    rut = models.CharField('RUT', max_length=12, unique=True)
    id_card_front = models.FileField(
        'Documento frontal cédula',
        upload_to='verifications/id_front/',
        storage=private_verification_storage,
        blank=True
    )
    id_card_back = models.FileField(
        'Documento trasero cédula',
        upload_to='verifications/id_back/',
        storage=private_verification_storage,
        blank=True
    )
    verification_status = models.CharField(
        'Estado de verificación',
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING
    )
    MAX_VISIT_FEE = 1_000_000
    visit_fee = models.DecimalField(
        'Tarifa de visita ($CLP)',
        max_digits=10,
        decimal_places=0,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(MAX_VISIT_FEE)],
        help_text='Monto en pesos chilenos que el cliente paga directamente al profesional, fuera de Overol.',
    )
    # Campo heredado: la suscripción ahora la paga el usuario (User.subscription_expires_at).
    subscription_expires_at = models.DateTimeField('Suscripción vigente hasta (histórico)', null=True, blank=True)
    accepts_urgent = models.BooleanField('Atiende solicitudes urgentes', default=False)
    urgent_suspended_until = models.DateTimeField('Suspendido de urgencias hasta', null=True, blank=True)
    rating_avg = models.DecimalField('Calificación promedio', max_digits=3, decimal_places=2, default=0.0)
    bio = models.CharField(max_length=500, blank=True)
    headline = models.CharField(max_length=160, blank=True)
    contact_preference = models.CharField(max_length=30, blank=True)
    certifications = models.FileField(upload_to='certifications/', blank=True)
    work_days = models.JSONField(default=list, blank=True)
    work_start = models.TimeField(null=True, blank=True)
    work_end = models.TimeField(null=True, blank=True)
    is_available = models.BooleanField(default=True)
    coverage_communes = models.JSONField(default=list, blank=True)
    service_latitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)
    service_longitude = models.DecimalField(max_digits=8, decimal_places=5, null=True, blank=True)

    class Meta:
        verbose_name = 'Perfil Profesional'
        verbose_name_plural = 'Perfiles Profesionales'

    def clean(self):
        super().clean()
        if self.rut:
            self.rut = validate_rut_chileno(self.rut)
        if self.service_latitude is not None and not -90 <= self.service_latitude <= 90:
            raise ValidationError({'service_latitude': 'La latitud debe estar entre -90 y 90.'})
        if self.service_longitude is not None and not -180 <= self.service_longitude <= 180:
            raise ValidationError({'service_longitude': 'La longitud debe estar entre -180 y 180.'})
        if (self.service_latitude is None) != (self.service_longitude is None):
            raise ValidationError('La latitud y la longitud deben enviarse juntas.')

    @property
    def is_urgent_suspended(self):
        return bool(self.urgent_suspended_until and self.urgent_suspended_until > timezone.now())

    @property
    def offers_urgent(self):
        return self.accepts_urgent and not self.is_urgent_suspended

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Profesional: {self.user.get_full_name()} - RUT: {self.rut} [{self.verification_status}]"


class ProfessionalWorkPhoto(models.Model):
    professional = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name='work_photos',
    )
    image = models.ImageField(upload_to='professional-work/')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at', 'pk')


class VerificationCaseMessage(models.Model):
    professional = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name='case_messages')
    message = models.TextField()
    admin_response = models.TextField(blank=True)
    admin_read_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)


class VerificationThreadMessage(models.Model):
    professional = models.ForeignKey(
        ProfessionalProfile,
        on_delete=models.CASCADE,
        related_name='thread_messages',
    )
    sender = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='verification_messages',
    )
    body = models.TextField()
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('created_at', 'pk')


class PasswordResetCode(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='password_reset_codes')
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at',)