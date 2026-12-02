from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.db.models import Q

from apps.authentication.models import ProfessionalProfile
from apps.catalog.models import Specialty


class VisitRequest(models.Model):
	class Status(models.TextChoices):
		PENDING = 'PENDING', 'Pendiente'
		ACCEPTED = 'ACCEPTED', 'Aceptada'
		REJECTED = 'REJECTED', 'Rechazada'
		CANCELLED = 'CANCELLED', 'Cancelada'
		EXPIRED = 'EXPIRED', 'Vencida'
		PROFESSIONAL_FINISHED = 'PROFESSIONAL_FINISHED', 'Finalizada por profesional'
		COMPLETED = 'COMPLETED', 'Completada'
		FORCED_CLOSED = 'FORCED_CLOSED', 'Cerrada por administración'

	client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='visit_requests')
	professional = models.ForeignKey(ProfessionalProfile, on_delete=models.PROTECT, related_name='visit_requests')
	specialty = models.ForeignKey(
		Specialty,
		on_delete=models.PROTECT,
		null=True,
		blank=True,
		related_name='visit_requests',
	)
	trade = models.ForeignKey(
		'catalog.ProfessionalTrade',
		on_delete=models.PROTECT,
		null=True,
		blank=True,
		related_name='visit_requests',
	)
	problem_description = models.TextField()
	tentative_schedule = models.CharField(max_length=255, blank=True)
	visit_date = models.DateField(null=True, blank=True)
	visit_time = models.CharField(max_length=40, blank=True)
	commune = models.CharField(max_length=120, blank=True)
	home_zone = models.ForeignKey('catalog.HomeZone', on_delete=models.PROTECT, null=True, blank=True, related_name='visit_requests')
	visit_address = models.CharField(max_length=255)
	status = models.CharField(max_length=30, choices=Status.choices, default=Status.PENDING)
	is_urgent = models.BooleanField('Solicitud urgente', default=False)
	rejection_reason = models.TextField(blank=True)
	cancelled_by = models.CharField(max_length=20, blank=True)
	cancel_reason = models.CharField(max_length=500, blank=True)
	expires_at = models.DateTimeField(null=True, blank=True)
	professional_confirmed_at = models.DateTimeField(null=True, blank=True)
	client_confirmed_at = models.DateTimeField(null=True, blank=True)
	completed_at = models.DateTimeField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)

	class Meta:
		ordering = ('-created_at',)

	def accept(self):
		if self.status != self.Status.PENDING:
			raise ValueError('Solo se pueden aceptar solicitudes pendientes.')
		if self.professional.verification_status != ProfessionalProfile.VerificationStatus.APPROVED:
			raise ValueError('El profesional no está verificado.')
		self.status = self.Status.ACCEPTED
		self.save(update_fields=['status', 'updated_at'])

	def reject(self, reason):
		if self.status != self.Status.PENDING:
			raise ValueError('Solo se pueden rechazar solicitudes pendientes.')
		if not reason:
			raise ValueError('El rechazo requiere un motivo.')
		self.status = self.Status.REJECTED
		self.rejection_reason = reason
		self.save(update_fields=['status', 'rejection_reason', 'updated_at'])

	def cancel(self):
		if self.status not in (self.Status.PENDING, self.Status.ACCEPTED):
			raise ValueError('Solo se pueden cancelar solicitudes pendientes o aceptadas.')
		self.status = self.Status.CANCELLED
		self.save(update_fields=['status', 'updated_at'])

	def cancel_by_professional(self, reason):
		if self.status != self.Status.ACCEPTED:
			raise ValueError('Solo se pueden cancelar solicitudes aceptadas.')
		if not reason or len(reason) > 500:
			raise ValueError('El motivo debe tener entre 1 y 500 caracteres.')
		self.status = self.Status.CANCELLED
		self.cancelled_by = 'PROFESSIONAL'
		self.cancel_reason = reason
		self.save(update_fields=['status', 'cancelled_by', 'cancel_reason', 'updated_at'])

	def finish_by_professional(self):
		if self.status != self.Status.ACCEPTED:
			raise ValueError('Solo se pueden finalizar servicios aceptados.')
		self.status = self.Status.PROFESSIONAL_FINISHED
		self.professional_confirmed_at = timezone.now()
		update_fields = ['status', 'professional_confirmed_at', 'updated_at']
		if self.client_confirmed_at:
			self.status = self.Status.COMPLETED
			self.completed_at = timezone.now()
			update_fields.extend(['status', 'completed_at'])
		self.save(update_fields=update_fields)

	def confirm_by_client(self):
		if self.status not in (self.Status.ACCEPTED, self.Status.PROFESSIONAL_FINISHED):
			raise ValueError('El cliente solo puede confirmar un servicio activo.')
		self.client_confirmed_at = timezone.now()
		update_fields = ['status', 'client_confirmed_at', 'updated_at']
		if self.professional_confirmed_at:
			self.status = self.Status.COMPLETED
			self.completed_at = timezone.now()
			update_fields.append('completed_at')
		self.save(update_fields=update_fields)


class Rating(models.Model):
	visit = models.ForeignKey(VisitRequest, on_delete=models.CASCADE, related_name='ratings')
	author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ratings_given')
	target = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ratings_received')
	trade = models.ForeignKey('catalog.ProfessionalTrade', on_delete=models.SET_NULL, null=True, blank=True, related_name='ratings')
	quality = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
	punctuality = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
	treatment = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
	comment = models.TextField(blank=True)
	is_visible = models.BooleanField(default=True)
	is_reported = models.BooleanField(default=False)
	report_reason = models.CharField(max_length=500, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		constraints = [models.UniqueConstraint(fields=('visit', 'author'), name='unique_rating_per_author_visit')]


class AfterSalesClaim(models.Model):
	class Status(models.TextChoices):
		OPEN = 'OPEN', 'Abierto'
		PROFESSIONAL_RESPONDED = 'PROFESSIONAL_RESPONDED', 'Respondido por profesional'
		ESCALATED = 'ESCALATED', 'Escalado'
		MEDIATED = 'MEDIATED', 'Mediación'
		RESOLVED = 'RESOLVED', 'Resuelto'

	visit = models.OneToOneField(VisitRequest, on_delete=models.CASCADE, related_name='after_sales_claim')
	client = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='claims_opened')
	description = models.TextField()
	professional_response = models.TextField(blank=True)
	admin_message = models.TextField(blank=True)
	admin_resolution = models.TextField(blank=True)
	status = models.CharField(max_length=30, choices=Status.choices, default=Status.OPEN)
	created_at = models.DateTimeField(auto_now_add=True)
	resolved_at = models.DateTimeField(null=True, blank=True)


class SupportTicket(models.Model):
	class Status(models.TextChoices):
		OPEN = 'OPEN', 'Abierto'
		IN_REVIEW = 'IN_REVIEW', 'En revisión'
		RESOLVED = 'RESOLVED', 'Resuelto'

	class Category(models.TextChoices):
		GENERAL = 'GENERAL', 'Consulta general'
		REQUEST = 'REQUEST', 'Problema con una solicitud'
		NEW_TRADE = 'NEW_TRADE', 'Agregar un oficio'
		ACCOUNT = 'ACCOUNT', 'Cuenta o suscripción'
		APPEAL = 'APPEAL', 'Apelación de strike'

	user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='support_tickets')
	category = models.CharField(max_length=20, choices=Category.choices, default=Category.GENERAL)
	visit = models.ForeignKey(VisitRequest, on_delete=models.PROTECT, null=True, blank=True, related_name='support_tickets')
	subject = models.CharField(max_length=160)
	description = models.TextField()
	response = models.TextField(blank=True)
	status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)


class SupportTicketMessage(models.Model):
	ticket = models.ForeignKey(SupportTicket, on_delete=models.CASCADE, related_name='messages')
	sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='support_messages')
	body = models.TextField()
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ('created_at', 'pk')


class Notification(models.Model):
	recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
	title = models.CharField(max_length=160)
	message = models.TextField()
	related_visit = models.ForeignKey(VisitRequest, on_delete=models.CASCADE, null=True, blank=True, related_name='notifications')
	is_read = models.BooleanField(default=False)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ('-created_at',)


class ProfessionalContent(models.Model):
	class Module(models.TextChoices):
		TAX = 'TAX', 'Tributario'
		SAFETY = 'SAFETY', 'Seguridad'
		MANAGEMENT = 'MANAGEMENT', 'Gestión'

	title = models.CharField(max_length=160)
	description = models.TextField(blank=True)
	module = models.CharField(max_length=20, choices=Module.choices)
	url = models.URLField()
	is_external = models.BooleanField(default=False)
	is_visible = models.BooleanField(default=True)
	order = models.PositiveIntegerField(default=0)


class ContentProgress(models.Model):
	professional = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name='content_progress')
	content = models.ForeignKey(ProfessionalContent, on_delete=models.CASCADE, related_name='progress')
	completed_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		constraints = [models.UniqueConstraint(fields=('professional', 'content'), name='unique_content_progress')]


class UrgentStrike(models.Model):
	"""Falta de un profesional en el apartado urgente (no aceptó a tiempo o la agregó un admin)."""

	class Status(models.TextChoices):
		ACTIVE = 'ACTIVE', 'Vigente'
		SERVED = 'SERVED', 'Cumplido con suspensión'
		REVOKED = 'REVOKED', 'Anulado'

	class AppealStatus(models.TextChoices):
		NONE = '', 'Sin apelación'
		PENDING = 'PENDING', 'Apelación pendiente'
		ACCEPTED = 'ACCEPTED', 'Apelación aceptada'
		REJECTED = 'REJECTED', 'Apelación rechazada'

	professional = models.ForeignKey(ProfessionalProfile, on_delete=models.CASCADE, related_name='urgent_strikes')
	visit = models.ForeignKey(VisitRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='urgent_strikes')
	reason = models.CharField(max_length=500)
	status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
	created_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.PROTECT,
		null=True,
		blank=True,
		related_name='urgent_strikes_created',
	)
	suspension_until = models.DateTimeField(null=True, blank=True)
	appeal_status = models.CharField(max_length=20, choices=AppealStatus.choices, blank=True, default=AppealStatus.NONE)
	appeal_ticket = models.OneToOneField(
		'SupportTicket',
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name='urgent_strike',
	)
	revoked_by = models.ForeignKey(
		settings.AUTH_USER_MODEL,
		on_delete=models.PROTECT,
		null=True,
		blank=True,
		related_name='urgent_strikes_revoked',
	)
	revoke_reason = models.CharField(max_length=500, blank=True)
	revoked_at = models.DateTimeField(null=True, blank=True)
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ('-created_at', '-pk')
		constraints = [
			models.UniqueConstraint(
				fields=('visit',),
				condition=Q(visit__isnull=False),
				name='one_urgent_strike_per_visit',
			),
		]

	def __str__(self):
		return f'Strike #{self.pk} - {self.professional_id} [{self.status}]'


class AdminAuditLog(models.Model):
	administrator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='admin_actions')
	action = models.CharField(max_length=120)
	reason = models.TextField()
	target_type = models.CharField(max_length=120)
	target_id = models.PositiveBigIntegerField()
	created_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ('-created_at',)
