"""Pruebas de foto personal, tarifa de visita, fotos de trabajos y certificaciones públicas.

Incluye pruebas unitarias (serializadores y modelo) y de integración (flujos completos por la API).
"""
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.authentication.models import ProfessionalProfile, User
from apps.authentication.serializers import ProfilePhotoSerializer, ProfileSerializer
from apps.catalog.models import ProfessionalTrade, Specialty, TradeCategory
from apps.visits.models import VisitRequest

MEDIA_TEMP = tempfile.mkdtemp(prefix='overol-test-media-')


def make_image(name='foto.png', image_format='PNG', color='blue'):
    content = BytesIO()
    Image.new('RGB', (16, 16), color=color).save(content, format=image_format)
    content_type = 'image/png' if image_format == 'PNG' else 'image/jpeg'
    return SimpleUploadedFile(name, content.getvalue(), content_type=content_type)


def make_pdf(name='certificado.pdf'):
    return SimpleUploadedFile(
        name,
        b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n',
        content_type='application/pdf',
    )


@override_settings(MEDIA_ROOT=MEDIA_TEMP)
class BaseFotosTarifaTest(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMP, ignore_errors=True)

    def setUp(self):
        self.pro_user = User.objects.create_user(
            email='pro.fotos@overol.cl', password='PasswordSegura123!',
            first_name='Ana', last_name='Rojas', role=User.Role.PROFESSIONAL,
        )
        self.profile = ProfessionalProfile.objects.create(
            user=self.pro_user,
            rut='11111111-1',
            verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
            subscription_expires_at=timezone.now() + timedelta(days=30),
            visit_fee=15000,
        )
        # El perfil público solo existe si el profesional tiene al menos un oficio activo
        base_category = TradeCategory.objects.create(name='Oficio base fotos', keywords='base')
        ProfessionalTrade.objects.create(professional=self.profile, category=base_category)
        self.client_user = User.objects.create_user(
            email='cliente.fotos@overol.cl', password='PasswordSegura123!',
            first_name='Luis', last_name='Soto', role=User.Role.CLIENT,
        )
        self.pro_api = APIClient()
        self.pro_api.force_authenticate(self.pro_user)
        self.client_api = APIClient()
        self.client_api.force_authenticate(self.client_user)


# ----------------------------------------------------------------------
# Pruebas unitarias
# ----------------------------------------------------------------------

class TarifaUnitTests(BaseFotosTarifaTest):
    def test_serializer_rechaza_tarifa_negativa(self):
        serializer = ProfileSerializer(self.pro_user, data={'visit_fee': -1}, partial=True)
        self.assertFalse(serializer.is_valid())
        self.assertIn('visit_fee', serializer.errors)

    def test_serializer_rechaza_tarifa_sobre_el_maximo(self):
        serializer = ProfileSerializer(
            self.pro_user, data={'visit_fee': ProfessionalProfile.MAX_VISIT_FEE + 1}, partial=True,
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn('visit_fee', serializer.errors)

    def test_serializer_acepta_tarifa_valida(self):
        serializer = ProfileSerializer(self.pro_user, data={'visit_fee': 25000}, partial=True)
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_serializer_rechaza_tarifa_de_cliente(self):
        serializer = ProfileSerializer(self.client_user, data={'visit_fee': 25000}, partial=True)
        self.assertFalse(serializer.is_valid())
        self.assertIn('visit_fee', serializer.errors)

    def test_modelo_valida_rango_de_tarifa(self):
        self.profile.visit_fee = Decimal('-5')
        with self.assertRaises(ValidationError):
            self.profile.full_clean()


class FotoPersonalUnitTests(BaseFotosTarifaTest):
    def test_acepta_png_y_jpg(self):
        for upload in (make_image('a.png'), make_image('b.jpg', 'JPEG')):
            self.assertTrue(ProfilePhotoSerializer(data={'photo': upload}).is_valid())

    def test_rechaza_formato_no_permitido(self):
        serializer = ProfilePhotoSerializer(
            data={'photo': SimpleUploadedFile('a.gif', b'GIF89a', content_type='image/gif')}
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn('JPG o PNG', str(serializer.errors))

    def test_rechaza_extension_que_no_coincide_con_el_contenido(self):
        serializer = ProfilePhotoSerializer(data={'photo': make_image('falsa.jpg', 'PNG')})
        self.assertFalse(serializer.is_valid())

    def test_rechaza_archivo_mayor_a_5_mb(self):
        serializer = ProfilePhotoSerializer(
            data={'photo': SimpleUploadedFile('grande.png', b'x' * (5 * 1024 * 1024 + 1))}
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn('5 MB', str(serializer.errors))


# ----------------------------------------------------------------------
# Pruebas de integración (API)
# ----------------------------------------------------------------------

class TarifaIntegrationTests(BaseFotosTarifaTest):
    def test_profesional_edita_su_tarifa_y_se_ve_en_el_perfil_publico(self):
        response = self.pro_api.patch('/api/auth/me/', {'visit_fee': 22000}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.visit_fee, 22000)

        public = APIClient().get(f'/api/catalog/professionals/{self.profile.pk}/')
        self.assertEqual(public.status_code, 200)
        self.assertEqual(Decimal(public.data['visit_fee']), Decimal('22000'))

    def test_tarifa_invalida_no_se_guarda(self):
        response = self.pro_api.patch('/api/auth/me/', {'visit_fee': -100}, format='json')
        self.assertEqual(response.status_code, 400)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.visit_fee, 15000)

    def test_cliente_no_puede_fijar_tarifa(self):
        response = self.client_api.patch('/api/auth/me/', {'visit_fee': 5000}, format='json')
        self.assertEqual(response.status_code, 400)


class FotoPersonalIntegrationTests(BaseFotosTarifaTest):
    def test_profesional_sube_reemplaza_y_elimina_su_foto(self):
        response = self.pro_api.put('/api/auth/me/photo/', {'photo': make_image('uno.png')}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['profile_photo'])
        self.pro_user.refresh_from_db()
        first_name = self.pro_user.profile_photo.name
        storage = self.pro_user.profile_photo.storage
        self.assertTrue(storage.exists(first_name))

        response = self.pro_api.put('/api/auth/me/photo/', {'photo': make_image('dos.png', color='red')}, format='multipart')
        self.assertEqual(response.status_code, 200)
        self.pro_user.refresh_from_db()
        self.assertNotEqual(self.pro_user.profile_photo.name, first_name)
        self.assertFalse(storage.exists(first_name), 'La foto anterior debe borrarse del almacenamiento')

        me = self.pro_api.get('/api/auth/me/')
        self.assertTrue(me.data['profile_photo'])

        second_name = self.pro_user.profile_photo.name
        response = self.pro_api.delete('/api/auth/me/photo/')
        self.assertEqual(response.status_code, 204)
        self.pro_user.refresh_from_db()
        self.assertFalse(self.pro_user.profile_photo)
        self.assertFalse(storage.exists(second_name))

    def test_cliente_sube_su_foto(self):
        response = self.client_api.post('/api/auth/me/photo/', {'photo': make_image('c.jpg', 'JPEG')}, format='multipart')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client_api.get('/api/auth/me/photo/').data['profile_photo'], response.data['profile_photo'])

    def test_foto_invalida_responde_400(self):
        response = self.client_api.put(
            '/api/auth/me/photo/',
            {'photo': SimpleUploadedFile('x.gif', b'GIF89a', content_type='image/gif')},
            format='multipart',
        )
        self.assertEqual(response.status_code, 400)

    def test_requiere_autenticacion(self):
        self.assertEqual(APIClient().get('/api/auth/me/photo/').status_code, 401)
        self.assertEqual(
            APIClient().put('/api/auth/me/photo/', {'photo': make_image()}, format='multipart').status_code,
            401,
        )

    def test_foto_del_profesional_aparece_en_el_perfil_publico_para_clientes(self):
        self.pro_api.put('/api/auth/me/photo/', {'photo': make_image()}, format='multipart')
        response = self.client_api.get(f'/api/catalog/professionals/{self.profile.pk}/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['profile_photo'])

    def test_profesional_ve_la_foto_del_cliente_en_la_solicitud(self):
        category = TradeCategory.objects.create(name='Gasfitería fotos', keywords='fugas')
        specialty = Specialty.objects.create(category=category, name='Fugas fotos')
        trade = ProfessionalTrade.objects.create(professional=self.profile, category=category)
        self.profile.specialties.add(specialty)
        visit = VisitRequest.objects.create(
            client=self.client_user,
            professional=self.profile,
            trade=trade,
            specialty=specialty,
            problem_description='Fuga en la cocina',
            commune='Santiago',
        )
        self.client_api.put('/api/auth/me/photo/', {'photo': make_image('cliente.png')}, format='multipart')

        from apps.visits.serializers import VisitRequestSerializer
        request = type('R', (), {'user': self.pro_user, 'build_absolute_uri': staticmethod(lambda u: 'http://testserver' + u)})()
        data = VisitRequestSerializer(visit, context={'request': request}).data
        self.assertTrue(data['counterpart_photo'])
        self.assertIn('/media/profiles/', data['counterpart_photo'])


class FotosTrabajoIntegrationTests(BaseFotosTarifaTest):
    def test_profesional_reemplaza_una_foto_de_trabajo(self):
        created = self.pro_api.post(
            '/api/professionals/me/work-photos/', {'image': make_image('t1.png')}, format='multipart',
        )
        self.assertEqual(created.status_code, 201)
        photo = self.profile.work_photos.get()
        old_name = photo.image.name

        replaced = self.pro_api.put(
            f'/api/professionals/me/work-photos/{photo.pk}/',
            {'image': make_image('t1-nueva.png', color='green')},
            format='multipart',
        )
        self.assertEqual(replaced.status_code, 200, replaced.data)
        photo.refresh_from_db()
        self.assertNotEqual(photo.image.name, old_name)
        self.assertFalse(photo.image.storage.exists(old_name))
        self.assertEqual(self.profile.work_photos.count(), 1, 'Reemplazar no debe sumar fotos')

    def test_reemplazo_no_permite_fotos_de_otro_profesional(self):
        other_user = User.objects.create_user(
            email='otro.pro@overol.cl', password='PasswordSegura123!', role=User.Role.PROFESSIONAL,
        )
        other = ProfessionalProfile.objects.create(user=other_user, rut='22222222-2')
        photo = other.work_photos.create(image=make_image('ajena.png'))
        response = self.pro_api.put(
            f'/api/professionals/me/work-photos/{photo.pk}/', {'image': make_image()}, format='multipart',
        )
        self.assertEqual(response.status_code, 404)

    def test_cliente_no_puede_reemplazar_fotos(self):
        photo = self.profile.work_photos.create(image=make_image('t.png'))
        response = self.client_api.put(
            f'/api/professionals/me/work-photos/{photo.pk}/', {'image': make_image()}, format='multipart',
        )
        self.assertEqual(response.status_code, 403)

    def test_reemplazo_valida_el_formato(self):
        photo = self.profile.work_photos.create(image=make_image('t.png'))
        response = self.pro_api.put(
            f'/api/professionals/me/work-photos/{photo.pk}/',
            {'image': SimpleUploadedFile('x.gif', b'GIF89a', content_type='image/gif')},
            format='multipart',
        )
        self.assertEqual(response.status_code, 400)


class CertificacionesPublicasIntegrationTests(BaseFotosTarifaTest):
    def test_perfil_publico_lista_las_certificaciones_subidas(self):
        category = TradeCategory.objects.create(name='Electricidad certs', keywords='luz')
        ProfessionalTrade.objects.create(
            professional=self.profile, category=category, certification=make_pdf('sec.pdf'),
        )
        self.profile.certifications = make_pdf('general.pdf')
        self.profile.save()

        response = APIClient().get(f'/api/catalog/professionals/{self.profile.pk}/')
        self.assertEqual(response.status_code, 200)
        certs = response.data['certifications']
        self.assertEqual(len(certs), 2)
        self.assertEqual({c['category'] for c in certs}, {None, 'Electricidad certs'})
        self.assertTrue(all(c['url'] for c in certs))

    def test_oficio_desactivado_no_muestra_su_certificacion(self):
        category = TradeCategory.objects.create(name='Pintura certs', keywords='pintura')
        ProfessionalTrade.objects.create(
            professional=self.profile, category=category, certification=make_pdf(), is_active=False,
        )
        response = APIClient().get(f'/api/catalog/professionals/{self.profile.pk}/')
        self.assertEqual(response.data['certifications'], [])
