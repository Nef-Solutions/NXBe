from datetime import timedelta
from io import BytesIO

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image

from apps.authentication.models import ProfessionalProfile, User, VerificationThreadMessage
from apps.catalog.models import HomeZone, ProfessionalTrade, Specialty, TradeCategory
from apps.visits.models import (
    AfterSalesClaim,
    ContentProgress,
    Notification,
    ProfessionalContent,
    Rating,
    SupportTicket,
    VisitRequest,
)


class Command(BaseCommand):
    help = 'Crea usuarios, profesionales, oficios y especialidades para demostración.'

    @transaction.atomic
    def handle(self, *args, **options):
        category_data = (
            ('Electricidad', 'enchufes,tableros eléctricos,iluminación,ventiladores', 'Enchufes e interruptores'),
            ('Gasfitería', 'fugas de agua,destapes,grifería,calefont,termo', 'Fugas de agua'),
            ('Carpintería', 'muebles,puertas,closets,pisos', 'Muebles a medida'),
            ('Pintura', 'pintura interior,pintura exterior,empastes,impermeabilización', 'Pintura interior'),
            ('Maestro multipropósito', 'reparaciones,instalaciones,mantención del hogar', 'Reparaciones generales'),
            ('Cerrajería', 'cerradura,llave,puerta', 'Apertura y cambio de cerraduras'),
        )
        categories = {}
        for name, keywords, specialty_name in category_data:
            category, _ = TradeCategory.objects.get_or_create(
                name=name,
                defaults={'keywords': keywords, 'is_active': True},
            )
            category.keywords = keywords
            category.is_active = True
            category.save(update_fields=['keywords', 'is_active'])
            specialty, _ = Specialty.objects.get_or_create(category=category, name=specialty_name)
            categories[name] = (category, specialty)

        def user(email, first_name, last_name, role, rut):
            account = User.objects.filter(email=email).first()
            if account is None:
                account = User(
                    email=email, username=email, first_name=first_name, last_name=last_name,
                    role=role, rut=rut, phone='+56900000000',
                    address='Direccion de demostracion 123', commune='Santiago',
                )
                account.set_password('OverolDemo123!')
                account.save()
            return account

        professionals = (
            ('profesional1@demo.overol.cl', 'Matías', 'Fuentes Rojas', '12345678-5', ('Electricidad', 'Carpintería')),
            ('profesional2@demo.overol.cl', 'Claudio', 'Araya Pinto', '98765432-5', ('Gasfitería', 'Pintura')),
            ('profesional3@demo.overol.cl', 'Rodrigo', 'Vera Contreras', '55555555-5', ('Cerrajería', 'Maestro multipropósito')),
        )
        profiles = {}
        for email, first_name, last_name, rut, category_names in professionals:
            account = user(email, first_name, last_name, User.Role.PROFESSIONAL, rut)
            account.account_status = User.AccountStatus.ACTIVE
            account.save(update_fields=['account_status'])
            profile, _ = ProfessionalProfile.objects.get_or_create(
                user=account, defaults={
                    'rut': account.rut,
                    'verification_status': ProfessionalProfile.VerificationStatus.APPROVED,
                    'bio': f'Especialista en {category_names[0].lower()} para el hogar.',
                    'headline': f'Profesional de {category_names[0]}',
                    'visit_fee': 10000,
                    'coverage_communes': ['Santiago', 'Ñuñoa', 'Providencia'],
                    'work_days': ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes'],
                    'work_start': '09:00',
                    'work_end': '18:00',
                },
            )
            profile.verification_status = ProfessionalProfile.VerificationStatus.APPROVED
            profile.visit_fee = profile.visit_fee or 10000
            profile.coverage_communes = ['Santiago', 'Ñuñoa', 'Providencia']
            profile.work_days = ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes']
            profile.work_start = profile.work_start or '09:00'
            profile.work_end = profile.work_end or '18:00'
            # El primer profesional de demo atiende el apartado urgente.
            profile.accepts_urgent = email == 'profesional1@demo.overol.cl'
            profile.save(update_fields=[
                'verification_status', 'visit_fee', 'coverage_communes', 'work_days',
                'work_start', 'work_end', 'accepts_urgent',
            ])
            profiles[email] = profile
            for name in category_names:
                category, specialty = categories[name]
                ProfessionalTrade.objects.get_or_create(
                    professional=profile,
                    category=category,
                    defaults={'years_experience': 5, 'description': specialty.name},
                )
                profile.specialties.add(specialty)

        client1 = user('cliente1@demo.overol.cl', 'Camila', 'Muñoz Herrera', User.Role.CLIENT, '22222222-2')
        client2 = user('cliente2@demo.overol.cl', 'Javiera', 'Salinas Ortiz', User.Role.CLIENT, '33333333-3')
        # La suscripción la pagan los usuarios: los clientes de demo quedan con una semana vigente.
        for demo_client in (client1, client2):
            if not demo_client.has_active_subscription:
                demo_client.subscription_expires_at = timezone.now() + timedelta(days=7)
                demo_client.save(update_fields=['subscription_expires_at'])
        admin = user('admin@demo.overol.cl', 'Equipo', 'Overol', User.Role.ADMIN, '44444444-4')
        admin.is_staff = True
        admin.is_superuser = True
        admin.save(update_fields=['is_staff', 'is_superuser'])

        for name in ('Cocina', 'Baño', 'Dormitorio', 'Living / comedor', 'Exterior', 'Otra zona'):
            HomeZone.objects.get_or_create(name=name)

        p1, p2 = profiles['profesional1@demo.overol.cl'], profiles['profesional2@demo.overol.cl']
        electric_trade = p1.trades.get(category__name='Electricidad')
        gas_trade = p2.trades.get(category__name='Gasfitería')
        visit_fixtures = (
            (client1, p1, electric_trade, 'Solicitud demo pendiente', VisitRequest.Status.PENDING),
            (client1, p2, gas_trade, 'Solicitud demo aceptada', VisitRequest.Status.ACCEPTED),
            (client1, p1, electric_trade, 'Servicio demo completado', VisitRequest.Status.COMPLETED),
            (client2, p1, electric_trade, 'Segundo servicio demo completado', VisitRequest.Status.COMPLETED),
        )
        visits = []
        for client, profile, trade, description, visit_status in visit_fixtures:
            is_completed = visit_status == VisitRequest.Status.COMPLETED
            visit, _ = VisitRequest.objects.get_or_create(
                client=client,
                professional=profile,
                problem_description=description,
                defaults={
                    'trade': trade,
                    'specialty': profile.specialties.filter(category=trade.category).first(),
                    'visit_address': client.address or 'Dirección de demostración',
                    'commune': 'Santiago',
                    'home_zone': HomeZone.objects.filter(name='Baño').first(),
                    'visit_date': timezone.localdate() - timedelta(days=1) if is_completed else timezone.localdate() + timedelta(days=1),
                    'visit_time': '10:00 - 11:00',
                    'status': visit_status,
                    'professional_confirmed_at': timezone.now() if is_completed else None,
                    'client_confirmed_at': timezone.now() if is_completed else None,
                    'completed_at': timezone.now() if is_completed else None,
                    'expires_at': timezone.now() + timedelta(hours=72),
                },
            )
            visits.append(visit)

        for visit, author in ((visits[2], client1), (visits[3], client2)):
            Rating.objects.get_or_create(
                visit=visit,
                author=author,
                defaults={
                    'target': visit.professional.user,
                    'trade': visit.trade,
                    'quality': 5,
                    'punctuality': 5,
                    'treatment': 5,
                    'comment': 'Servicio claro y puntual.',
                },
            )
        AfterSalesClaim.objects.get_or_create(
            visit=visits[2],
            defaults={
                'client': client1,
                'description': 'Consulta de seguimiento de demostración.',
            },
        )
        ticket, _ = SupportTicket.objects.get_or_create(
            user=client1,
            visit=visits[2],
            subject='Consulta de demostración',
            defaults={'description': 'Necesito ayuda con este servicio de ejemplo.'},
        )

        content_titles = (
            ('Orientación tributaria', ProfessionalContent.Module.TAX),
            ('Seguridad en terreno', ProfessionalContent.Module.SAFETY),
            ('Gestión del negocio', ProfessionalContent.Module.MANAGEMENT),
        )
        for index, (title, module) in enumerate(content_titles, start=1):
            ProfessionalContent.objects.get_or_create(
                title=title,
                defaults={
                    'description': 'Contenido de demostración para profesionales.',
                    'module': module,
                    'url': 'https://example.com/',
                    'is_external': True,
                    'order': index,
                },
            )
        if not ContentProgress.objects.filter(professional=p1).exists():
            first_content = ProfessionalContent.objects.filter(module=ProfessionalContent.Module.TAX).first()
            if first_content:
                ContentProgress.objects.get_or_create(professional=p1, content=first_content)
        if not Notification.objects.filter(recipient=client1, is_read=False).exists():
            Notification.objects.create(
                recipient=client1,
                title='Solicitud de demostración',
                message='Tienes novedades en una de tus solicitudes.',
                related_visit=visits[0],
            )

        pending_user = user(
            'verificacion@demo.overol.cl',
            'Profesional',
            'En revisión',
            User.Role.PROFESSIONAL,
            '66666666-6',
        )
        pending_profile, _ = ProfessionalProfile.objects.get_or_create(
            user=pending_user,
            defaults={
                'rut': pending_user.rut,
                'verification_status': ProfessionalProfile.VerificationStatus.PENDING,
                'bio': 'Perfil de demostración pendiente de revisión.',
                'coverage_communes': ['Santiago'],
                'work_days': ['Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes'],
                'work_start': '09:00',
                'work_end': '18:00',
            },
        )
        image_buffer = BytesIO()
        Image.new('RGB', (32, 20), color='lightgray').save(image_buffer, format='PNG')
        document_fields = []
        for field_name in ('id_card_front', 'id_card_back'):
            if not getattr(pending_profile, field_name):
                getattr(pending_profile, field_name).save(
                    f'demo-{field_name}.png',
                    ContentFile(image_buffer.getvalue(), name=f'demo-{field_name}.png'),
                    save=False,
                )
                document_fields.append(field_name)
        if document_fields:
            pending_profile.save(update_fields=document_fields)
        VerificationThreadMessage.objects.get_or_create(
            professional=pending_profile,
            sender=pending_user,
            body='Hola, quisiera consultar el estado de mi verificación.',
        )
        self.stdout.write(self.style.SUCCESS('Datos demo creados. Contraseña: OverolDemo123!'))
