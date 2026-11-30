"""Quién ve el nombre, la cobertura y el horario en el perfil público del catálogo."""
from datetime import time, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.authentication.models import ProfessionalProfile, User
from apps.catalog.models import ProfessionalTrade, TradeCategory


class VisibilidadPerfilPublicoTests(TestCase):
    def setUp(self):
        self.pro_user = User.objects.create_user(
            email='ana.cerrajera@overol.cl', password='PasswordSegura123!',
            first_name='Ana', last_name='Rojas', role=User.Role.PROFESSIONAL,
        )
        self.profile = ProfessionalProfile.objects.create(
            user=self.pro_user,
            rut='11111111-1',
            verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
            subscription_expires_at=timezone.now() + timedelta(days=30),
            coverage_communes=['Providencia'],
            work_days=['Lunes', 'Martes'],
            work_start=time(9, 0),
            work_end=time(18, 0),
        )
        category = TradeCategory.objects.create(name='Cerrajería visibilidad', keywords='llaves')
        ProfessionalTrade.objects.create(professional=self.profile, category=category)
        self.url = f'/api/catalog/professionals/{self.profile.pk}/'

    def _get_as(self, user=None):
        api = APIClient()
        if user:
            api.force_authenticate(user)
        response = api.get(self.url)
        self.assertEqual(response.status_code, 200)
        return response.data

    def _assert_visible(self, data):
        self.assertEqual(data['name'], 'Ana Rojas')
        self.assertEqual(data['coverage'], ['Providencia'])
        self.assertEqual(data['work_days'], ['Lunes', 'Martes'])
        self.assertEqual(str(data['work_start'])[:5], '09:00')

    def _assert_hidden(self, data):
        self.assertIsNone(data['name'])
        self.assertIsNone(data['first_name'])
        self.assertEqual(data['coverage'], [])
        self.assertEqual(data['work_days'], [])
        self.assertIsNone(data['work_start'])

    def test_cliente_con_sesion_ve_nombre_cobertura_y_horario(self):
        client_user = User.objects.create_user(
            email='cliente.vis@overol.cl', password='PasswordSegura123!', role=User.Role.CLIENT,
        )
        self._assert_visible(self._get_as(client_user))

    def test_el_propio_profesional_ve_su_perfil_completo(self):
        self._assert_visible(self._get_as(self.pro_user))

    def test_horario_editado_se_refleja_en_el_perfil_publico(self):
        api = APIClient()
        api.force_authenticate(self.pro_user)
        response = api.patch(
            '/api/professionals/me/availability/',
            {'work_days': ['Sábado'], 'work_start': '10:00', 'work_end': '14:00'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        data = self._get_as(self.pro_user)
        self.assertEqual(data['work_days'], ['Sábado'])
        self.assertEqual(str(data['work_start'])[:5], '10:00')
        self.assertEqual(str(data['work_end'])[:5], '14:00')

    def test_visitante_no_ve_datos_personales(self):
        self._assert_hidden(self._get_as())

    def test_otro_profesional_no_ve_datos_personales(self):
        other = User.objects.create_user(
            email='otro.vis@overol.cl', password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
        )
        self._assert_hidden(self._get_as(other))
