from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.utils import timezone
from PIL import Image
from datetime import timedelta
from rest_framework.exceptions import ValidationError
from apps.authentication.models import User, ProfessionalProfile
from apps.catalog.models import HomeZone, ProfessionalTrade, TradeCategory, Specialty
from apps.catalog.services import ProfessionalSearchService
from rest_framework.test import APIClient


class OfficialTradeCatalogSeedTests(TestCase):
    def test_official_trade_categories_are_seeded(self):
        expected_names = {
            'Gasfitería', 'Electricidad', 'Soldador', 'Carpintero', 'Electrónico',
            'Yesero', 'Aseo', 'Albañil', 'Ventanero', 'Guardia', 'Ceramista',
            'Pintor', 'Refrigeración', 'Aire acondicionado', 'Instalador de cámaras',
            'Destape de alcantarillado', 'Costurera', 'Peluquería a domicilio',
            'Mecánico', 'Cerrajería', 'Mueblista', 'Trazador', 'Ayudante por día',
            'Excavador', 'Instalador de piscinas', 'Vulcanización', 'Piso flotante',
            'Techumbre', 'Instalador de campanas de cocina', 'Ampliaciones',
            'Radier', 'Domótica', 'Iluminación', 'Decoración', 'Paneles solares',
            'Instalador', 'Instalación de malla anticaída', 'Cerradura inteligente',
            'Alarmas', 'Citófono y videoportero', 'Impermeabilizador', 'Tabiquero',
            'Papel mural', 'Cornisas y zócalos', 'Aislación térmica',
            'Fumigación y control de plagas', 'Lavado de alfombras', 'Lavado de autos',
            'Jardinero', 'Retiro de escombros', 'Regadío automático',
            'Instalador de bombas', 'Pasto sintético', 'Quinchos y parrillas',
            'Pérgolas y terrazas', 'Limpieza de piscinas', 'Cortinas roller y persianas',
            'Tapicería', 'Espejos y vidrios', 'Tinas y jacuzzis', 'Electromecánico',
            'Técnico de consolas', 'Cuidador de adulto mayor', 'Niñera',
            'Paseador de animales', 'Peluquería canina',
        }
        loaded_names = set(TradeCategory.objects.values_list('name', flat=True))
        self.assertTrue(expected_names.issubset(loaded_names))


class CatalogSearchTestCase(TestCase):
    def setUp(self):
        # 1. Crear zonas y categorías
        self.zona_cocina = HomeZone.objects.create(name="Cocina")
        self.cat_gasfiteria = TradeCategory.objects.create(
            name="Gasfiteria - pruebas",
            keywords="cañerías, fugas, calefont, llave"
        )
        self.cat_gasfiteria.home_zones.add(self.zona_cocina)
        
        self.especialidad_fugas = Specialty.objects.create(
            category=self.cat_gasfiteria,
            name="Reparación de Fugas"
        )

        # 2. Profesional Verificado
        self.user_aprobado = User.objects.create_user(
            username="pro_juan",
            email="juan@overol.cl",
            password="PasswordSegura123!",
            first_name="Juan",
            last_name="Pérez",
            role=User.Role.PROFESSIONAL
        )
        self.pro_aprobado = ProfessionalProfile.objects.create(
            user=self.user_aprobado,
            rut="11111111-1",
            verification_status=ProfessionalProfile.VerificationStatus.APPROVED,
            subscription_expires_at=timezone.now() + timedelta(days=30),
        )
        self.especialidad_fugas.professionals.add(self.pro_aprobado)

        # 3. Profesional Pendiente (No debe salir en las búsquedas)
        self.user_pendiente = User.objects.create_user(
            username="pro_pedro",
            email="pedro@overol.cl",
            password="PasswordSegura123!",
            first_name="Pedro",
            last_name="González",
            role=User.Role.PROFESSIONAL
        )
        self.pro_pendiente = ProfessionalProfile.objects.create(
            user=self.user_pendiente,
            rut="22222222-2",
            verification_status=ProfessionalProfile.VerificationStatus.PENDING
        )
        self.especialidad_fugas.professionals.add(self.pro_pendiente)

    def test_search_only_returns_approved_professionals(self):
        """Regla: Solo perfiles verificados deben aparecer en la búsqueda."""
        results = ProfessionalSearchService.search(category_id=self.cat_gasfiteria.id)
        self.assertEqual(results.count(), 1)
        self.assertEqual(results.first().user.email, "juan@overol.cl")

    def test_visitor_sees_only_basic_profile_data(self):
        """El visitante ve oficios y calificación; los detalles quedan para clientes con sesión."""
        trade, _ = ProfessionalTrade.objects.get_or_create(
            professional=self.pro_aprobado, category=self.cat_gasfiteria,
            defaults={'years_experience': 8, 'description': 'Gasfíter certificado'},
        )
        trade.certification.save('cert.pdf', SimpleUploadedFile('cert.pdf', b'%PDF-1.4 demo'), save=True)
        self.pro_aprobado.bio = 'Reparo fugas y calefonts.'
        self.pro_aprobado.visit_fee = 15000
        self.pro_aprobado.save(update_fields=['bio', 'visit_fee'])
        url = f'/api/catalog/professionals/{self.pro_aprobado.pk}/'

        visitor = APIClient().get(url).data
        self.assertEqual(visitor['categories'], ['Gasfiteria - pruebas'])
        self.assertEqual(visitor['years_experience'], 8)
        self.assertIn('rating_avg', visitor)
        self.assertEqual(visitor['bio'], '')
        self.assertIsNone(visitor['visit_fee'])
        self.assertEqual(visitor['certifications'], [])
        self.assertEqual(visitor['work_photos'], [])
        self.assertEqual(visitor['opinions'], [])
        self.assertIsNone(visitor['trades'][0]['certification'])
        self.assertEqual(visitor['trades'][0]['description'], '')

        viewer = User.objects.create_user(
            email='cliente.ver@overol.cl', password='PasswordSegura123!',
            first_name='Ana', last_name='Rojas', role=User.Role.CLIENT,
        )
        api = APIClient()
        api.force_authenticate(viewer)
        client_data = api.get(url).data
        self.assertEqual(client_data['bio'], 'Reparo fugas y calefonts.')
        self.assertEqual(len(client_data['certifications']), 1)
        self.assertTrue(client_data['trades'][0]['certification'])
        trade.certification.storage.delete(trade.certification.name)

    def test_professional_without_subscription_is_still_visible(self):
        # La suscripción ahora la paga el usuario: el profesional aparece sin ella.
        ProfessionalTrade.objects.get_or_create(professional=self.pro_aprobado, category=self.cat_gasfiteria)
        self.pro_aprobado.subscription_expires_at = None
        self.pro_aprobado.save(update_fields=['subscription_expires_at'])
        self.assertEqual(
            ProfessionalSearchService.search(category_id=self.cat_gasfiteria.id).count(),
            1,
        )
        response = APIClient().get(f'/api/catalog/professionals/{self.pro_aprobado.pk}/')
        self.assertEqual(response.status_code, 200)

    def test_urgent_filter_only_returns_professionals_with_urgent_enabled(self):
        ProfessionalTrade.objects.get_or_create(professional=self.pro_aprobado, category=self.cat_gasfiteria)
        self.assertEqual(
            ProfessionalSearchService.search(category_id=self.cat_gasfiteria.id, urgent=True).count(),
            0,
        )
        self.pro_aprobado.accepts_urgent = True
        self.pro_aprobado.save(update_fields=['accepts_urgent'])
        self.assertEqual(
            ProfessionalSearchService.search(category_id=self.cat_gasfiteria.id, urgent=True).count(),
            1,
        )
        self.pro_aprobado.urgent_suspended_until = timezone.now() + timedelta(days=30)
        self.pro_aprobado.save(update_fields=['urgent_suspended_until'])
        self.assertEqual(
            ProfessionalSearchService.search(category_id=self.cat_gasfiteria.id, urgent=True).count(),
            0,
        )

    def test_search_by_home_zone(self):
        """Regla: Filtrar por zona del hogar."""
        results = ProfessionalSearchService.search(zone_id=self.zona_cocina.id)
        self.assertEqual(results.count(), 1)

    def test_search_by_keyword(self):
        """Regla: Búsqueda por término libre (ej: 'calefont')."""
        results = ProfessionalSearchService.search(keyword="calefont")
        self.assertEqual(results.count(), 1)

    def test_search_endpoint_is_available_under_professionals_prefix(self):
        response = APIClient().get(
            '/api/professionals/search/',
            {'keyword': 'fugas', 'commune': '', 'category_id': ''},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        self.assertEqual(response.data['results'][0]['id'], self.pro_aprobado.id)

    def test_search_sqli_resilience(self):
        """Regla: Palabras clave con caracteres SQL no deben romper la búsqueda."""
        results = ProfessionalSearchService.search(keyword="' OR 1=1; --")
        self.assertEqual(results.count(), 0)

    def test_search_filters_specialty_and_commune(self):
        self.pro_aprobado.coverage_communes = ['Maipu']
        self.pro_aprobado.save(update_fields=['coverage_communes'])
        results = ProfessionalSearchService.search(
            specialty_id=self.especialidad_fugas.id,
            commune='Maipu',
        )
        self.assertEqual(results.count(), 1)
        self.assertEqual(results.first(), self.pro_aprobado)

    def test_radio_search_accepts_only_supported_radii(self):
        with self.assertRaises(ValidationError):
            ProfessionalSearchService.search(latitude='-33.5', longitude='-70.6', radius='2000')

    def test_radio_search_requires_postgis_or_reports_clear_error(self):
        if connection.vendor == 'postgresql':
            results = ProfessionalSearchService.search(
                latitude='-33.5', longitude='-70.6', radius='1000'
            )
            self.assertEqual(results.count(), 0)
        else:
            with self.assertRaisesMessage(ValidationError, 'PostgreSQL con PostGIS'):
                ProfessionalSearchService.search(
                    latitude='-33.5', longitude='-70.6', radius='1000'
                )

    def test_professional_can_update_availability_and_create_trade(self):
        client = APIClient()
        client.force_authenticate(self.user_aprobado)
        response = client.patch(
            '/api/professionals/me/availability/',
            {
                'work_days': ['lunes'],
                'work_start': '09:00',
                'work_end': '18:00',
                'coverage_communes': ['Maipu'],
                'latitude': '-33.51000',
                'longitude': '-70.75000',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.pro_aprobado.refresh_from_db()
        self.assertEqual(self.pro_aprobado.coverage_communes, ['Maipu'])
        response = client.post(
            '/api/professionals/me/trades/',
            {'category_id': self.cat_gasfiteria.pk, 'years_experience': 4, 'description': 'Mantenciones'},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.pro_aprobado.trades.count(), 1)

    def test_professional_can_replace_trade_experience_and_specialties(self):
        second_specialty = Specialty.objects.create(
            category=self.cat_gasfiteria,
            name='Instalaciones',
        )
        client = APIClient()
        client.force_authenticate(self.user_aprobado)
        trade = self.pro_aprobado.trades.create(category=self.cat_gasfiteria)
        self.pro_aprobado.specialties.add(self.especialidad_fugas)

        response = client.patch(
            f'/api/professionals/me/trades/{trade.pk}/',
            {'years_experience': 8, 'specialties': [second_specialty.pk]},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        trade.refresh_from_db()
        self.assertEqual(trade.years_experience, 8)
        self.assertEqual(
            list(self.pro_aprobado.specialties.values_list('pk', flat=True)),
            [second_specialty.pk],
        )
        self.assertEqual(
            response.data['specialties'],
            [{'id': second_specialty.pk, 'name': second_specialty.name}],
        )

        trade.is_active = False
        trade.save(update_fields=['is_active'])
        reactivate_response = client.patch(
            f'/api/professionals/me/trades/{trade.pk}/',
            {'is_active': True},
            format='json',
        )
        self.assertEqual(reactivate_response.status_code, 200)
        trade.refresh_from_db()
        self.assertTrue(trade.is_active)

    def test_nonexistent_trade_id_returns_404(self):
        client = APIClient()
        client.force_authenticate(self.user_aprobado)

        response = client.patch(
            '/api/professionals/me/trades/999999/',
            {'years_experience': 8},
            format='json',
        )

        self.assertEqual(response.status_code, 404)

    def test_trade_rejects_specialties_from_another_category(self):
        other_category = TradeCategory.objects.create(
            name='Electricidad de prueba',
            keywords='cableado',
        )
        other_specialty = Specialty.objects.create(
            category=other_category,
            name='Instalación eléctrica',
        )
        client = APIClient()
        client.force_authenticate(self.user_aprobado)

        response = client.post(
            '/api/professionals/me/trades/',
            {
                'category_id': self.cat_gasfiteria.pk,
                'years_experience': 4,
                'specialties': [other_specialty.pk],
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('specialties', response.data)

    def test_professional_can_upload_pdf_certification_for_a_trade(self):
        client = APIClient()
        client.force_authenticate(self.user_aprobado)
        certificate = SimpleUploadedFile(
            'certificacion.pdf',
            b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n',
            content_type='application/pdf',
        )

        response = client.post(
            '/api/professionals/me/trades/',
            {
                'category_id': self.cat_gasfiteria.pk,
                'years_experience': 4,
                'certification': certificate,
            },
            format='multipart',
        )

        self.assertEqual(response.status_code, 201)
        trade = self.pro_aprobado.trades.get()
        self.assertTrue(trade.certification)
        trade.certification.storage.delete(trade.certification.name)

        invalid = client.post(
            '/api/professionals/me/trades/',
            {
                'category_id': TradeCategory.objects.create(
                    name='Pintura de prueba',
                    keywords='pintura',
                ).pk,
                'certification': SimpleUploadedFile(
                    'certificacion.exe',
                    b'%PDF-1.4\n%%EOF',
                    content_type='application/pdf',
                ),
            },
            format='multipart',
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('Formato no permitido', str(invalid.data))

    @staticmethod
    def make_photo(name='trabajo.png'):
        content = BytesIO()
        Image.new('RGB', (12, 12), color='blue').save(content, format='PNG')
        return SimpleUploadedFile(name, content.getvalue(), content_type='image/png')

    def test_professional_can_upload_three_work_photos_for_public_profile(self):
        client = APIClient()
        client.force_authenticate(self.user_aprobado)
        for index in range(3):
            response = client.post(
                '/api/professionals/me/work-photos/',
                {'image': self.make_photo(f'trabajo-{index}.png')},
                format='multipart',
            )
            self.assertEqual(response.status_code, 201)

        limited_response = client.post(
            '/api/professionals/me/work-photos/',
            {'image': self.make_photo('trabajo-extra.png')},
            format='multipart',
        )
        self.assertEqual(limited_response.status_code, 400)
        self.assertIn('hasta 3 fotos', limited_response.data['detail'])

        public_response = APIClient().get(
            f'/api/catalog/professionals/{self.pro_aprobado.pk}/'
        )
        self.assertEqual(public_response.status_code, 200)
        # El visitante no ve las fotos; un cliente con sesión sí
        self.assertEqual(public_response.data['work_photos'], [])
        viewer = User.objects.create_user(
            email='cliente.fotos@overol.cl', password='PasswordSegura123!',
            first_name='Ana', last_name='Rojas', role=User.Role.CLIENT,
        )
        client_api = APIClient()
        client_api.force_authenticate(viewer)
        client_response = client_api.get(f'/api/catalog/professionals/{self.pro_aprobado.pk}/')
        self.assertEqual(len(client_response.data['work_photos']), 3)
        for photo in self.pro_aprobado.work_photos.all():
            photo.image.storage.delete(photo.image.name)

    def test_work_photo_upload_rejects_invalid_format_and_oversized_file(self):
        client = APIClient()
        client.force_authenticate(self.user_aprobado)
        invalid = client.post(
            '/api/professionals/me/work-photos/',
            {'image': SimpleUploadedFile('fake.gif', b'not an image', content_type='image/gif')},
            format='multipart',
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('JPG o PNG', str(invalid.data))

        oversized = client.post(
            '/api/professionals/me/work-photos/',
            {'image': SimpleUploadedFile('large.png', b'x' * (5 * 1024 * 1024 + 1))},
            format='multipart',
        )
        self.assertEqual(oversized.status_code, 400)
        self.assertIn('5 MB', str(oversized.data))

    def test_client_cannot_manage_professional_availability(self):
        client_user = User.objects.create_user(
            username='catalog_client', email='catalog.client@overol.cl',
            password='PasswordSegura123!', role=User.Role.CLIENT,
        )
        client = APIClient()
        client.force_authenticate(client_user)
        response = client.get('/api/professionals/me/availability/')
        self.assertEqual(response.status_code, 403)