"""El profesional recibe una notificación cuando un cliente le envía una solicitud."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import ProfessionalProfile, User
from apps.catalog.models import ProfessionalTrade, Specialty, TradeCategory

from .models import Notification, VisitRequest


class NotificacionNuevaSolicitudTests(TestCase):
    def setUp(self):
        self.client_user = User.objects.create_user(
            email='cliente.notif@overol.cl', password='PasswordSegura123!',
            first_name='Luis', last_name='Soto', role=User.Role.CLIENT,
            subscription_expires_at=timezone.now() + timedelta(days=30),
        )
        self.pro_user = User.objects.create_user(
            email='pro.notif@overol.cl', password='PasswordSegura123!',
            first_name='Ana', last_name='Rojas', role=User.Role.PROFESSIONAL,
        )
        self.professional = ProfessionalProfile.objects.create(
            user=self.pro_user, rut='11111111-1',
            verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
            subscription_expires_at=timezone.now() + timedelta(days=30),
            work_days=['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo'],
            work_start='08:00', work_end='20:00',
            is_available=True, coverage_communes=['Maipú'],
        )
        category = TradeCategory.objects.create(name='Cerrajería notificaciones', keywords='llave')
        self.trade = ProfessionalTrade.objects.create(professional=self.professional, category=category)
        self.specialty = Specialty.objects.create(category=category, name='Apertura de puertas')
        self.specialty.professionals.add(self.professional)
        self.api = APIClient()
        self.api.force_authenticate(self.client_user)

    def payload(self):
        return {
            'professional': self.professional.pk,
            'trade': self.trade.pk,
            'specialty': self.specialty.pk,
            'problem_description': 'Se me quedaron las llaves adentro',
            'visit_date': (timezone.localdate() + timedelta(days=2)).isoformat(),
            'visit_time': '10:00 - 11:00',
            'commune': 'Maipú',
            'visit_address': 'Calle de prueba 123',
        }

    def test_crear_solicitud_notifica_al_profesional(self):
        response = self.api.post('/api/requests/', self.payload(), format='json')
        self.assertEqual(response.status_code, 201, response.data)

        visit = VisitRequest.objects.get(pk=response.data['id'])
        notifications = Notification.objects.filter(recipient=self.pro_user)
        self.assertEqual(notifications.count(), 1)
        notification = notifications.get()
        self.assertEqual(notification.title, 'Nueva solicitud de visita')
        self.assertEqual(notification.related_visit, visit)
        self.assertFalse(notification.is_read)
        self.assertIn('Luis Soto', notification.message)
        self.assertIn('Apertura de puertas', notification.message)
        self.assertIn('Maipú', notification.message)

    def test_el_profesional_la_ve_en_sus_notificaciones(self):
        self.api.post('/api/requests/', self.payload(), format='json')
        pro_api = APIClient()
        pro_api.force_authenticate(self.pro_user)
        response = pro_api.get('/api/notifications/')
        self.assertEqual(response.status_code, 200)
        items = response.data['results'] if isinstance(response.data, dict) else response.data
        self.assertEqual([n['title'] for n in items], ['Nueva solicitud de visita'])

    def test_el_cliente_no_recibe_esa_notificacion(self):
        self.api.post('/api/requests/', self.payload(), format='json')
        self.assertFalse(Notification.objects.filter(recipient=self.client_user).exists())

    def test_solicitud_rechazada_por_validacion_no_notifica(self):
        payload = self.payload()
        payload['visit_date'] = (timezone.localdate() - timedelta(days=1)).isoformat()
        response = self.api.post('/api/requests/', payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Notification.objects.exists())
