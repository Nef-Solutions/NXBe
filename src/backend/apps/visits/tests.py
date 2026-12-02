from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory

from apps.authentication.models import ProfessionalProfile, User
from apps.catalog.models import Specialty, TradeCategory

from .models import Notification, ProfessionalContent, Rating, SupportTicket, VisitRequest
from .serializers import RatingSerializer, VisitRequestSerializer
from .services import expire_pending_requests


class VisitLifecycleTestCase(TestCase):
	def setUp(self):
		self.client_user = User.objects.create_user(
			username='cliente', email='cliente@test.cl', password='PasswordSegura123!', role=User.Role.CLIENT
		)
		self.professional_user = User.objects.create_user(
			username='profesional', email='profesional@test.cl', password='PasswordSegura123!', role=User.Role.PROFESSIONAL
		)
		self.professional = ProfessionalProfile.objects.create(
			user=self.professional_user, rut='11111111-1', verification_status=ProfessionalProfile.VerificationStatus.APPROVED
		)
		category = TradeCategory.objects.create(name='Electricidad - pruebas', keywords='enchufe, cable')
		self.specialty = Specialty.objects.create(category=category, name='Instalaciones electricas - pruebas')
		self.specialty.professionals.add(self.professional)
		self.visit = VisitRequest.objects.create(
			client=self.client_user,
			professional=self.professional,
			specialty=self.specialty,
			problem_description='No funciona un enchufe',
			visit_address='Calle de prueba 123',
		)

	def test_visit_requires_both_confirmations(self):
		self.visit.accept()
		self.visit.finish_by_professional()
		self.assertEqual(self.visit.status, VisitRequest.Status.PROFESSIONAL_FINISHED)
		self.visit.confirm_by_client()
		self.assertEqual(self.visit.status, VisitRequest.Status.COMPLETED)

	def test_pending_visit_cannot_be_finished(self):
		with self.assertRaises(ValueError):
			self.visit.finish_by_professional()

	def test_rejection_requires_reason(self):
		with self.assertRaises(ValueError):
			self.visit.reject('')


class VisitBusinessRulesTestCase(TestCase):
	def setUp(self):
		self.api = APIClient()
		self.factory = APIRequestFactory()
		self.client_user = User.objects.create_user(
			username='client_api', email='client.api@test.cl',
			password='PasswordSegura123!', role=User.Role.CLIENT,
			subscription_expires_at=timezone.now() + timedelta(days=30),
		)
		self.professional_user = User.objects.create_user(
			username='professional_api', email='professional.api@test.cl',
			password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
		)
		self.professional = ProfessionalProfile.objects.create(
			user=self.professional_user, rut='11111111-1',
			verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			work_days=['monday'], work_start='09:00', work_end='17:00',
			is_available=True, coverage_communes=['Maipu'],
		)
		category = TradeCategory.objects.create(name='Gasfiteria de visitas - pruebas', keywords='agua')
		self.specialty = Specialty.objects.create(category=category, name='Reparaciones - pruebas')
		self.specialty.professionals.add(self.professional)

	def build_visit_payload(self, date=None, visit_time='10:00 - 11:00'):
		return {
			'professional': self.professional.pk,
			'specialty': self.specialty.pk,
			'problem_description': 'Fuga de agua',
			'visit_date': date or (timezone.localdate() + timedelta(days=(7 - timezone.localdate().weekday()) % 7 or 7)),
			'visit_time': visit_time,
			'commune': 'Maipu',
			'visit_address': 'Direccion de prueba 1',
		}

	def test_visit_rejects_day_and_time_outside_professional_schedule(self):
		next_tuesday = timezone.localdate() + timedelta(days=(8 - timezone.localdate().weekday()) % 7 or 7)
		day_payload = self.build_visit_payload(date=next_tuesday)
		request = self.factory.post('/api/requests/', day_payload, format='json')
		request.user = self.client_user
		serializer = VisitRequestSerializer(data=day_payload, context={'request': request})
		self.assertFalse(serializer.is_valid())
		self.assertIn('visit_date', serializer.errors)

		next_monday = timezone.localdate() + timedelta(days=(7 - timezone.localdate().weekday()) % 7 or 7)
		payload = self.build_visit_payload(date=next_monday, visit_time='18:00 - 19:00')
		request = self.factory.post('/api/requests/', payload, format='json')
		request.user = self.client_user
		serializer = VisitRequestSerializer(data=payload, context={'request': request})
		self.assertFalse(serializer.is_valid())
		self.assertIn('visit_time', serializer.errors)

	def test_visit_creation_sets_seventy_two_hour_expiry(self):
		next_monday = timezone.localdate() + timedelta(days=(7 - timezone.localdate().weekday()) % 7 or 7)
		payload = self.build_visit_payload(date=next_monday)
		request = self.factory.post('/api/requests/', payload, format='json')
		request.user = self.client_user
		serializer = VisitRequestSerializer(data=payload, context={'request': request})
		self.assertTrue(serializer.is_valid(), serializer.errors)
		visit = serializer.save()
		self.assertAlmostEqual(
			(visit.expires_at - visit.created_at).total_seconds(),
			timedelta(hours=72).total_seconds(),
			delta=2,
		)

	def test_visit_cannot_be_requested_without_client_subscription(self):
		self.client_user.subscription_expires_at = None
		self.client_user.save(update_fields=['subscription_expires_at'])
		payload = self.build_visit_payload()
		request = self.factory.post('/api/requests/', payload, format='json')
		request.user = self.client_user
		serializer = VisitRequestSerializer(data=payload, context={'request': request})
		self.assertFalse(serializer.is_valid())
		self.assertIn('suscripción mensual vigente', str(serializer.errors))

	def test_expiration_changes_status_and_notifies_once_per_run(self):
		visit = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Antigua', visit_address='Direccion',
		)
		VisitRequest.objects.filter(pk=visit.pk).update(
			expires_at=timezone.now() - timedelta(seconds=1)
		)
		old_but_not_expired = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Antigua con plazo vigente', visit_address='Direccion',
		)
		VisitRequest.objects.filter(pk=old_but_not_expired.pk).update(
			created_at=timezone.now() - timedelta(days=31),
			expires_at=timezone.now() + timedelta(days=1),
		)
		count = expire_pending_requests()
		visit.refresh_from_db()
		old_but_not_expired.refresh_from_db()
		self.assertEqual(count, 1)
		self.assertEqual(visit.status, VisitRequest.Status.EXPIRED)
		self.assertEqual(old_but_not_expired.status, VisitRequest.Status.PENDING)
		# Un aviso para el cliente y otro para el profesional, solo en la primera pasada.
		notified = Notification.objects.filter(related_visit=visit)
		self.assertEqual(
			set(notified.values_list('recipient', flat=True)),
			{self.client_user.pk, self.professional.user_id},
		)
		self.assertEqual(notified.count(), 2)
		self.assertEqual(expire_pending_requests(), 0)
		self.assertEqual(notified.count(), 2)

	def completed_visit(self):
		visit = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Completada', visit_address='Direccion',
			status=VisitRequest.Status.PROFESSIONAL_FINISHED,
			professional_confirmed_at=timezone.now(),
		)
		visit.confirm_by_client()
		return visit

	def test_rating_is_allowed_once_within_thirty_days(self):
		visit = self.completed_visit()
		request = self.factory.post('/api/ratings/', {}, format='json')
		request.user = self.client_user
		payload = {
			'visit': visit.pk, 'quality': 5, 'punctuality': 4,
			'treatment': 5, 'comment': 'Buen servicio',
		}
		serializer = RatingSerializer(data=payload, context={'request': request})
		self.assertTrue(serializer.is_valid(), serializer.errors)
		serializer.save()
		duplicate = RatingSerializer(data=payload, context={'request': request})
		self.assertFalse(duplicate.is_valid())
		self.assertIn('visit', duplicate.errors)

	def test_rating_requires_comment(self):
		visit = self.completed_visit()
		for author in (self.client_user, self.professional_user):
			request = self.factory.post('/api/ratings/', {}, format='json')
			request.user = author
			for payload_comment in (None, '', '   '):
				payload = {'visit': visit.pk, 'quality': 5, 'punctuality': 5, 'treatment': 5}
				if payload_comment is not None:
					payload['comment'] = payload_comment
				serializer = RatingSerializer(data=payload, context={'request': request})
				self.assertFalse(serializer.is_valid())
				self.assertIn('comment', serializer.errors)

	def test_rating_expires_thirty_days_after_completion(self):
		visit = self.completed_visit()
		visit.completed_at = timezone.now() - timedelta(days=31)
		visit.save(update_fields=['completed_at'])
		request = self.factory.post('/api/ratings/', {}, format='json')
		request.user = self.client_user
		serializer = RatingSerializer(data={
			'visit': visit.pk, 'quality': 5, 'punctuality': 5, 'treatment': 5,
		}, context={'request': request})
		self.assertFalse(serializer.is_valid())
		self.assertIn('visit', serializer.errors)

	def test_contacts_are_hidden_before_acceptance_and_visible_only_to_parties_after(self):
		visit = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Contacto', visit_address='Direccion',
		)
		self.client_user.phone = '999999999'
		self.client_user.save(update_fields=['phone'])
		request = self.factory.get('/api/requests/')
		request.user = self.client_user
		serializer = VisitRequestSerializer(visit, context={'request': request})
		self.assertIsNone(serializer.data['phone'])
		visit.accept()
		serializer = VisitRequestSerializer(visit, context={'request': request})
		self.professional_user.phone = '888888888'
		self.professional_user.save(update_fields=['phone'])
		self.assertEqual(
			VisitRequestSerializer(visit, context={'request': request}).data['phone'],
			self.professional_user.phone,
		)
		outsider = User.objects.create_user(username='outsider', email='outsider@test.cl', password='PasswordSegura123!')
		request.user = outsider
		self.assertIsNone(VisitRequestSerializer(visit, context={'request': request}).data['phone'])

	def test_ticket_requires_owned_visit_and_admin_can_resolve_it(self):
		visit = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Ticket', visit_address='Direccion',
		)
		self.api.force_authenticate(self.client_user)
		response = self.api.post('/api/tickets/', {
			'visit': visit.pk, 'subject': 'Problema', 'description': 'x' * 501,
		}, format='json')
		self.assertEqual(response.status_code, 400)
		response = self.api.post('/api/tickets/', {
			'visit': visit.pk, 'subject': 'Problema', 'description': 'No puedo continuar',
		}, format='json')
		self.assertEqual(response.status_code, 201)
		ticket = SupportTicket.objects.get(pk=response.data['id'])
		admin = User.objects.create_superuser(
			username='visit_admin', email='visit.admin@test.cl',
			password='PasswordSegura123!',
		)
		admin.role = User.Role.ADMIN
		admin.save(update_fields=['role'])
		self.api.force_authenticate(admin)
		response = self.api.post(
			f'/api/tickets/{ticket.pk}/resolve/',
			{'response': 'Resuelto'},
			format='json',
		)
		self.assertEqual(response.status_code, 200)
		ticket.refresh_from_db()
		self.assertEqual(ticket.status, SupportTicket.Status.RESOLVED)

	def test_admin_moderation_lists_comments_with_author_and_alerts(self):
		visit = VisitRequest.objects.create(
			client=self.client_user, professional=self.professional, specialty=self.specialty,
			problem_description='Moderación', visit_address='Direccion',
		)
		rude = Rating.objects.create(
			visit=visit, author=self.client_user, target=self.professional_user,
			quality=3, punctuality=3, treatment=4, comment='El maestro es un inútil y un ladrón',
		)
		kind = Rating.objects.create(
			visit=visit, author=self.professional_user, target=self.client_user,
			quality=5, punctuality=5, treatment=5, comment='Cliente muy amable',
		)
		self.api.force_authenticate(self.client_user)
		self.assertEqual(self.api.get('/api/admin/ratings/').status_code, 403)

		admin = User.objects.create_superuser(
			username='moderation_admin', email='moderation.admin@test.cl', password='PasswordSegura123!',
		)
		admin.role = User.Role.ADMIN
		admin.save(update_fields=['role'])
		self.api.force_authenticate(admin)

		def ids(query=''):
			data = self.api.get(f'/api/admin/ratings/{query}').data
			return [row['id'] for row in data['results']]

		self.assertEqual(set(ids()), {rude.pk, kind.pk})
		self.assertEqual(ids('?review=true'), [rude.pk])
		self.assertEqual(ids('?author_role=CLIENT'), [rude.pk])
		self.assertEqual(ids('?author_role=PROFESSIONAL'), [kind.pk])
		self.assertEqual(ids('?q=amable'), [kind.pk])
		row = self.api.get('/api/admin/ratings/?review=true').data['results'][0]
		self.assertEqual(row['author_email'], self.client_user.email)
		self.assertEqual(row['author_role'], 'CLIENT')
		self.assertEqual(row['target_role'], 'PROFESSIONAL')
		self.assertIn('inutil', row['flagged_terms'])
		self.assertIn('ladron', row['flagged_terms'])
		self.assertFalse(row['low_treatment'])

		response = self.api.post(f'/api/admin/ratings/{rude.pk}/hide/', {'reason': 'Lenguaje ofensivo'}, format='json')
		self.assertEqual(response.status_code, 200)
		self.assertFalse(response.data['is_visible'])
		self.assertEqual(ids('?visible=false'), [rude.pk])

	def test_general_tickets_without_a_visit_reach_the_admin(self):
		self.api.force_authenticate(self.client_user)
		response = self.api.post('/api/tickets/', {
			'category': 'NEW_TRADE', 'subject': 'Agregar un oficio', 'description': 'Falta reparación de ascensores',
		}, format='json')
		self.assertEqual(response.status_code, 201, response.data)
		self.assertIsNone(response.data['visit'])
		self.assertEqual(response.data['category_label'], 'Agregar un oficio')
		ticket = SupportTicket.objects.get(pk=response.data['id'])
		self.assertEqual(ticket.messages.get().body, 'Falta reparación de ascensores')
		response = self.api.post('/api/tickets/', {'subject': 'Duda', 'description': 'Hola'}, format='json')
		self.assertEqual(response.data['category'], 'GENERAL')
		response = self.api.post('/api/tickets/', {
			'category': 'REQUEST', 'subject': 'Sin solicitud', 'description': 'x',
		}, format='json')
		self.assertEqual(response.status_code, 400)
		response = self.api.post('/api/tickets/', {
			'category': 'APPEAL', 'subject': 'Apelo', 'description': 'x',
		}, format='json')
		self.assertEqual(response.status_code, 400)

		other = User.objects.create_user(
			username='other_ticket', email='other.ticket@test.cl', password='PasswordSegura123!',
			role=User.Role.CLIENT,
		)
		self.api.force_authenticate(other)
		self.assertEqual(len(self.api.get('/api/tickets/').data), 0)
		self.assertEqual(self.api.get(f'/api/tickets/{ticket.pk}/messages/').status_code, 403)

		admin = User.objects.create_superuser(
			username='ticket_admin', email='ticket.admin@test.cl', password='PasswordSegura123!',
		)
		admin.role = User.Role.ADMIN
		admin.save(update_fields=['role'])
		self.api.force_authenticate(admin)
		listed = self.api.get('/api/tickets/?category=NEW_TRADE').data
		listed = listed.get('results', listed) if isinstance(listed, dict) else listed
		self.assertEqual([t['id'] for t in listed], [ticket.pk])
		self.assertEqual(listed[0]['user_email'], self.client_user.email)
		self.assertEqual(listed[0]['user_role'], 'CLIENT')

	def test_professional_center_is_role_protected_and_progress_is_recorded(self):
		content = ProfessionalContent.objects.create(
			title='Seguridad', module=ProfessionalContent.Module.SAFETY,
			url='https://example.com/seguridad', is_visible=True,
		)
		self.api.force_authenticate(self.client_user)
		self.assertEqual(self.api.get('/api/professional-center/content/').status_code, 403)
		self.api.force_authenticate(self.professional_user)
		response = self.api.get('/api/professional-center/content/')
		self.assertEqual(response.status_code, 200)
		response = self.api.post(
			'/api/professional-center/progress/',
			{'content': content.pk},
			format='json',
		)
		self.assertEqual(response.status_code, 201)


class SafetyResourcesSeedTests(TestCase):
	def test_safety_videos_channels_and_playlist_are_seeded(self):
		expected_urls = {
			'https://www.youtube.com/watch?v=Y2kBQFdJMz4',
			'https://www.youtube.com/watch?v=E78Lo3FAGko',
			'https://www.youtube.com/watch?v=UHRJ1-CwsWE',
			'https://www.youtube.com/watch?v=fsG0sJlIgLI',
			'https://www.youtube.com/watch?v=eUIvPfOQ2k4',
			'https://www.youtube.com/watch?v=cpcqOQSIGY0',
			'https://youtube.com/@gestorcalidadssoma',
			'https://youtube.com/@mutualtv',
			'https://youtube.com/playlist?list=PLWCrmTUW4-e_rzvkeyXgqEkEk4GemRvM0',
		}
		loaded_urls = set(
			ProfessionalContent.objects.filter(module=ProfessionalContent.Module.SAFETY)
			.values_list('url', flat=True)
		)
		self.assertTrue(expected_urls.issubset(loaded_urls))


class AdminStatsTests(TestCase):
	def test_admin_stats_count_users_verified_professionals_and_requests(self):
		api = APIClient()
		client = User.objects.create_user(
			username='stats_client', email='stats.client@test.cl', password='PasswordSegura123!',
			role=User.Role.CLIENT, subscription_expires_at=timezone.now() + timedelta(days=10),
		)
		User.objects.create_user(
			username='stats_client2', email='stats.client2@test.cl', password='PasswordSegura123!',
			role=User.Role.CLIENT,
		)
		verified_user = User.objects.create_user(
			username='stats_pro', email='stats.pro@test.cl', password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
		)
		pending_user = User.objects.create_user(
			username='stats_pro2', email='stats.pro2@test.cl', password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
		)
		verified = ProfessionalProfile.objects.create(
			user=verified_user, rut='11111111-1', verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
			work_days=['monday'], work_start='09:00', work_end='17:00', is_available=True, coverage_communes=['Maipu'],
		)
		ProfessionalProfile.objects.create(
			user=pending_user, rut='22222222-2', work_days=['monday'], work_start='09:00', work_end='17:00',
			coverage_communes=['Maipu'],
		)
		category = TradeCategory.objects.create(name='Estadísticas - pruebas', keywords='x')
		specialty = Specialty.objects.create(category=category, name='Estadísticas - especialidad')
		for state in (VisitRequest.Status.PENDING, VisitRequest.Status.COMPLETED, VisitRequest.Status.COMPLETED):
			VisitRequest.objects.create(
				client=client, professional=verified, specialty=specialty, status=state,
				problem_description='x', visit_address='Direccion',
			)

		api.force_authenticate(client)
		self.assertEqual(api.get('/api/auth/admin/stats/').status_code, 403)

		admin = User.objects.create_superuser(
			username='stats_admin', email='stats.admin@test.cl', password='PasswordSegura123!',
		)
		admin.role = User.Role.ADMIN
		admin.save(update_fields=['role'])
		api.force_authenticate(admin)
		data = api.get('/api/auth/admin/stats/').data
		self.assertEqual(data['users']['total'], 4)
		self.assertEqual(data['users']['clients'], 2)
		self.assertEqual(data['users']['professionals'], 2)
		self.assertEqual(data['professionals'], {'verified': 1, 'pending': 1, 'rejected': 0})
		self.assertEqual(data['subscriptions']['active'], 1)
		self.assertEqual(data['requests']['total'], 3)
		self.assertEqual(data['requests']['by_status']['COMPLETED'], 2)
		self.assertEqual(data['requests']['by_status']['PENDING'], 1)
		self.assertEqual(len(data['weeks']), 12)
		self.assertEqual(data['weeks'][-1]['requests'], 3)
		self.assertEqual(data['weeks'][-1]['new_users'], 4)
		self.assertEqual(sum(w['requests'] for w in data['weeks']), 3)
		self.assertEqual(data['top_trades'], [{'name': 'Otros', 'total': 3}])

		# Versión heredada (/api/admin/stats/): conteos agrupados por estado sin duplicar filas.
		legacy = api.get('/api/admin/stats/').data
		self.assertEqual(legacy['requests_by_status'], {'PENDING': 1, 'COMPLETED': 2})
		self.assertEqual(legacy['verified_professionals'], 1)


class AdminContentAndAuditTests(TestCase):
	"""Pantallas «Contenidos» y «Trazabilidad» del panel: CRUD del centro profesional, bitácora con
	el nombre del administrador y cambio de estado de un ticket."""

	def setUp(self):
		self.api = APIClient()
		self.admin = User.objects.create_superuser(
			username='content_admin', email='content.admin@test.cl', password='PasswordSegura123!',
			first_name='Ana', last_name='Admin',
		)
		self.admin.role = User.Role.ADMIN
		self.admin.save(update_fields=['role'])
		self.client_user = User.objects.create_user(
			username='content_client', email='content.client@test.cl', password='PasswordSegura123!',
			role=User.Role.CLIENT,
		)

	def test_admin_manages_content_and_sees_hidden_ones(self):
		self.api.force_authenticate(self.client_user)
		self.assertEqual(self.api.get('/api/admin/professional-center/content/').status_code, 403)

		self.api.force_authenticate(self.admin)
		created = self.api.post('/api/admin/professional-center/content/', {
			'title': 'Boleta de honorarios', 'description': 'Cómo emitirla', 'module': 'TAX',
			'url': 'https://www.sii.cl', 'is_external': True, 'order': 1,
		}, format='json')
		self.assertEqual(created.status_code, 201)
		cid = created.data['id']
		self.assertEqual(self.api.patch(
			f'/api/admin/professional-center/content/{cid}/', {'title': 'Boleta electrónica'}, format='json',
		).data['title'], 'Boleta electrónica')
		self.assertEqual(self.api.delete(f'/api/admin/professional-center/content/{cid}/').status_code, 204)

		listed = {item['id']: item for item in self.api.get('/api/admin/professional-center/content/').data}
		self.assertIn(cid, listed)
		self.assertFalse(listed[cid]['is_visible'])
		self.assertTrue(self.api.patch(
			f'/api/admin/professional-center/content/{cid}/', {'is_visible': True}, format='json',
		).data['is_visible'])

		log = self.api.get('/api/admin/audit-log/?action=create_professional_content').data
		self.assertEqual(log['count'], 1)
		entry = log['results'][0]
		self.assertEqual(entry['administrator_name'], 'Ana Admin')
		self.assertEqual(entry['administrator_email'], 'content.admin@test.cl')
		self.assertEqual(entry['target_id'], cid)

	def test_ticket_status_change_is_audited(self):
		ticket = SupportTicket.objects.create(user=self.client_user, subject='Ayuda', description='x')
		self.api.force_authenticate(self.client_user)
		self.assertEqual(self.api.patch(f'/api/tickets/{ticket.pk}/status/', {'status': 'IN_REVIEW'},
										format='json').status_code, 403)
		self.api.force_authenticate(self.admin)
		response = self.api.patch(f'/api/tickets/{ticket.pk}/status/', {'status': 'IN_REVIEW'}, format='json')
		self.assertEqual(response.data['status'], 'IN_REVIEW')
		self.assertEqual(self.api.patch(f'/api/tickets/{ticket.pk}/status/', {'status': 'RESOLVED'},
										format='json').status_code, 400)
		log = self.api.get('/api/admin/audit-log/?action=ticket_status_change&from=2000-01-01').data
		self.assertEqual(log['count'], 1)
		self.assertEqual(self.api.get('/api/admin/audit-log/?from=ayer').status_code, 400)
