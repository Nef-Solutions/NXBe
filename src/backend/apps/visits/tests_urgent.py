from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import ProfessionalProfile, User
from apps.catalog.models import ProfessionalTrade, Specialty, TradeCategory

from .models import AdminAuditLog, Notification, SupportTicket, UrgentStrike, VisitRequest
from .services import URGENT_STRIKE_LIMIT, add_urgent_strike, expire_pending_requests


class UrgentRequestsTestCase(TestCase):
	def setUp(self):
		self.api = APIClient()
		self.client_user = User.objects.create_user(
			username='urgent_client', email='urgent.client@test.cl',
			password='PasswordSegura123!', role=User.Role.CLIENT,
			subscription_expires_at=timezone.now() + timedelta(days=30),
		)
		self.professional_user = User.objects.create_user(
			username='urgent_pro', email='urgent.pro@test.cl',
			password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
		)
		self.professional = ProfessionalProfile.objects.create(
			user=self.professional_user, rut='11111111-1',
			verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			work_days=['monday'], work_start='09:00', work_end='17:00',
			is_available=True, accepts_urgent=True,
		)
		self.admin = User.objects.create_user(
			username='urgent_admin', email='urgent.admin@test.cl',
			password='PasswordSegura123!', role=User.Role.ADMIN,
		)
		category = TradeCategory.objects.create(name='Gasfitería urgente - pruebas', keywords='fuga')
		self.specialty = Specialty.objects.create(category=category, name='Fugas urgentes - pruebas')
		self.specialty.professionals.add(self.professional)
		self.trade = ProfessionalTrade.objects.create(professional=self.professional, category=category)

	def urgent_payload(self, **extra):
		return {
			'professional': self.professional.pk,
			'trade': self.trade.pk,
			'problem_description': 'Se rompió una cañería',
			'visit_address': 'Calle 1',
			'is_urgent': True,
			**extra,
		}

	def create_urgent(self):
		self.api.force_authenticate(self.client_user)
		response = self.api.post('/api/requests/', self.urgent_payload(), format='json')
		self.assertEqual(response.status_code, 201, response.data)
		return VisitRequest.objects.get(pk=response.data['id'])

	def expire(self, visit):
		VisitRequest.objects.filter(pk=visit.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
		return expire_pending_requests()

	def test_urgent_request_has_three_hour_window_and_skips_schedule(self):
		visit = self.create_urgent()
		self.assertTrue(visit.is_urgent)
		self.assertEqual(visit.visit_date, timezone.localdate())
		self.assertAlmostEqual(
			(visit.expires_at - visit.created_at).total_seconds(),
			timedelta(hours=3).total_seconds(),
			delta=2,
		)
		self.assertTrue(
			Notification.objects.filter(recipient=self.professional_user, related_visit=visit).exists()
		)

	def test_urgent_request_requires_professional_with_urgent_enabled(self):
		self.professional.accepts_urgent = False
		self.professional.save(update_fields=['accepts_urgent'])
		self.api.force_authenticate(self.client_user)
		response = self.api.post('/api/requests/', self.urgent_payload(), format='json')
		self.assertEqual(response.status_code, 400)

	def test_client_without_subscription_cannot_request_urgent(self):
		self.client_user.subscription_expires_at = None
		self.client_user.save(update_fields=['subscription_expires_at'])
		self.api.force_authenticate(self.client_user)
		response = self.api.post('/api/requests/', self.urgent_payload(), format='json')
		self.assertEqual(response.status_code, 400)
		self.assertIn('suscripción', str(response.data))

	def test_search_endpoint_filters_by_urgent(self):
		response = self.api.get('/api/professionals/search/', {'urgent': 'true'})
		self.assertEqual(response.status_code, 200)
		ids = [row['id'] for row in response.data['results']]
		self.assertIn(self.professional.pk, ids)
		self.assertTrue(all(row['accepts_urgent'] for row in response.data['results']))

	def test_expired_urgent_request_gives_one_strike(self):
		visit = self.create_urgent()
		self.assertEqual(self.expire(visit), 1)
		visit.refresh_from_db()
		self.assertEqual(visit.status, VisitRequest.Status.EXPIRED)
		self.assertEqual(UrgentStrike.objects.filter(professional=self.professional, visit=visit).count(), 1)
		self.assertEqual(expire_pending_requests(), 0)
		self.assertEqual(UrgentStrike.objects.count(), 1)

	def test_accepted_or_cancelled_urgent_request_gives_no_strike(self):
		accepted = self.create_urgent()
		self.api.force_authenticate(self.professional_user)
		self.assertEqual(self.api.post(f'/api/requests/{accepted.pk}/accept/').status_code, 200)
		cancelled = self.create_urgent()
		self.assertEqual(self.api.post(f'/api/requests/{cancelled.pk}/cancel/').status_code, 200)
		self.expire(accepted)
		self.expire(cancelled)
		self.assertFalse(UrgentStrike.objects.exists())

	def test_professional_cannot_accept_after_three_hours(self):
		visit = self.create_urgent()
		VisitRequest.objects.filter(pk=visit.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
		self.api.force_authenticate(self.professional_user)
		response = self.api.post(f'/api/requests/{visit.pk}/accept/')
		self.assertEqual(response.status_code, 409)
		self.assertEqual(UrgentStrike.objects.count(), 1)

	def test_three_strikes_suspend_urgent_for_one_month(self):
		for _ in range(URGENT_STRIKE_LIMIT):
			visit = self.create_urgent()
			self.expire(visit)
			self.professional.refresh_from_db()
			if not self.professional.accepts_urgent:
				break
		self.professional.refresh_from_db()
		self.assertTrue(self.professional.is_urgent_suspended)
		self.assertFalse(self.professional.accepts_urgent)
		self.assertGreaterEqual(
			self.professional.urgent_suspended_until,
			timezone.now() + timedelta(days=27),
		)
		self.assertEqual(
			UrgentStrike.objects.filter(status=UrgentStrike.Status.SERVED).count(),
			URGENT_STRIKE_LIMIT,
		)
		self.api.force_authenticate(self.professional_user)
		response = self.api.patch('/api/professionals/me/availability/', {'accepts_urgent': True}, format='json')
		self.assertEqual(response.status_code, 403)

	def test_professional_can_toggle_urgent_from_availability(self):
		self.api.force_authenticate(self.professional_user)
		response = self.api.patch('/api/professionals/me/availability/', {'accepts_urgent': False}, format='json')
		self.assertEqual(response.status_code, 200)
		self.assertFalse(response.data['accepts_urgent'])
		self.assertEqual(response.data['urgent_strikes'], 0)
		self.professional.refresh_from_db()
		self.assertFalse(self.professional.accepts_urgent)

	def test_professional_can_appeal_strike_through_support(self):
		strike = add_urgent_strike(self.professional, 'Prueba')
		self.api.force_authenticate(self.professional_user)
		listing = self.api.get('/api/urgent/strikes/')
		self.assertEqual(listing.status_code, 200)
		self.assertEqual(listing.data['active_strikes'], 1)
		response = self.api.post(f'/api/urgent/strikes/{strike.pk}/appeal/', {'message': 'Estaba sin señal.'}, format='json')
		self.assertEqual(response.status_code, 201)
		strike.refresh_from_db()
		self.assertEqual(strike.appeal_status, UrgentStrike.AppealStatus.PENDING)
		ticket = SupportTicket.objects.get(pk=strike.appeal_ticket_id)
		self.assertEqual(ticket.user, self.professional_user)
		self.assertIn(f'#{strike.pk}', ticket.subject)
		again = self.api.post(f'/api/urgent/strikes/{strike.pk}/appeal/', {'message': 'Otra vez'}, format='json')
		self.assertEqual(again.status_code, 409)

	def test_other_users_cannot_appeal_or_manage_strikes(self):
		strike = add_urgent_strike(self.professional, 'Prueba')
		self.api.force_authenticate(self.client_user)
		self.assertEqual(
			self.api.post(f'/api/urgent/strikes/{strike.pk}/appeal/', {'message': 'x'}, format='json').status_code,
			403,
		)
		self.assertEqual(self.api.get('/api/admin/urgent/strikes/').status_code, 403)
		self.assertEqual(
			self.api.post('/api/admin/urgent/strikes/', {'professional': self.professional.pk, 'reason': 'x'}, format='json').status_code,
			403,
		)

	def test_admin_can_add_and_remove_strikes(self):
		self.api.force_authenticate(self.admin)
		response = self.api.post(
			'/api/admin/urgent/strikes/',
			{'professional': self.professional.pk, 'reason': 'Reclamo de cliente'},
			format='json',
		)
		self.assertEqual(response.status_code, 201)
		self.assertEqual(response.data['summary']['active_strikes'], 1)
		strike_id = response.data['id']
		listing = self.api.get('/api/admin/urgent/strikes/', {'professional': self.professional.pk})
		self.assertEqual(listing.data['active_strikes'], 1)
		removed = self.api.post(f'/api/admin/urgent/strikes/{strike_id}/revoke/', {'reason': 'Error'}, format='json')
		self.assertEqual(removed.status_code, 200)
		self.assertEqual(removed.data['status'], UrgentStrike.Status.REVOKED)
		self.assertEqual(removed.data['summary']['active_strikes'], 0)
		self.assertEqual(
			self.api.post(f'/api/admin/urgent/strikes/{strike_id}/revoke/', {'reason': 'Error'}, format='json').status_code,
			409,
		)
		self.assertTrue(AdminAuditLog.objects.filter(action='add_urgent_strike').exists())
		self.assertTrue(AdminAuditLog.objects.filter(action='revoke_urgent_strike').exists())

	def test_admin_third_strike_suspends_and_revoking_lifts_suspension(self):
		self.api.force_authenticate(self.admin)
		ids = []
		for index in range(URGENT_STRIKE_LIMIT):
			response = self.api.post(
				'/api/admin/urgent/strikes/',
				{'professional': self.professional.pk, 'reason': f'Falta {index}'},
				format='json',
			)
			ids.append(response.data['id'])
		self.assertIsNotNone(response.data['summary']['suspended_until'])
		self.professional.refresh_from_db()
		self.assertTrue(self.professional.is_urgent_suspended)

		response = self.api.post(f'/api/admin/urgent/strikes/{ids[0]}/revoke/', {'reason': 'Apelación válida'}, format='json')
		self.assertEqual(response.status_code, 200)
		self.assertIsNone(response.data['summary']['suspended_until'])
		self.assertEqual(response.data['summary']['active_strikes'], URGENT_STRIKE_LIMIT - 1)
		self.professional.refresh_from_db()
		self.assertFalse(self.professional.is_urgent_suspended)

	def test_admin_resolves_appeal(self):
		strike = add_urgent_strike(self.professional, 'Prueba')
		self.api.force_authenticate(self.professional_user)
		self.api.post(f'/api/urgent/strikes/{strike.pk}/appeal/', {'message': 'Apelo'}, format='json')
		self.api.force_authenticate(self.admin)
		response = self.api.post(f'/api/admin/urgent/strikes/{strike.pk}/reject-appeal/', {'reason': 'Sin pruebas'}, format='json')
		self.assertEqual(response.status_code, 200)
		strike.refresh_from_db()
		self.assertEqual(strike.appeal_status, UrgentStrike.AppealStatus.REJECTED)
		self.assertEqual(strike.status, UrgentStrike.Status.ACTIVE)
		self.assertEqual(strike.appeal_ticket.status, SupportTicket.Status.RESOLVED)

		second = add_urgent_strike(self.professional, 'Otra')
		self.api.force_authenticate(self.professional_user)
		self.api.post(f'/api/urgent/strikes/{second.pk}/appeal/', {'message': 'Apelo'}, format='json')
		self.api.force_authenticate(self.admin)
		response = self.api.post(f'/api/admin/urgent/strikes/{second.pk}/revoke/', {'reason': 'Aceptada'}, format='json')
		second.refresh_from_db()
		self.assertEqual(second.appeal_status, UrgentStrike.AppealStatus.ACCEPTED)
		self.assertEqual(second.status, UrgentStrike.Status.REVOKED)
		self.assertEqual(second.appeal_ticket.status, SupportTicket.Status.RESOLVED)
