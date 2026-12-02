from django.db import migrations, models


def classify_existing_tickets(apps, schema_editor):
    """Los tickets anteriores nacieron desde una solicitud (o como apelación de un strike)."""
    SupportTicket = apps.get_model('visits', 'SupportTicket')
    UrgentStrike = apps.get_model('visits', 'UrgentStrike')
    appeal_ids = UrgentStrike.objects.exclude(appeal_ticket=None).values_list('appeal_ticket_id', flat=True)
    SupportTicket.objects.filter(pk__in=list(appeal_ids)).update(category='APPEAL')
    SupportTicket.objects.filter(category='GENERAL').exclude(visit=None).update(category='REQUEST')


class Migration(migrations.Migration):

    dependencies = [
        ('visits', '0008_visitrequest_is_urgent_urgentstrike'),
    ]

    operations = [
        migrations.AddField(
            model_name='supportticket',
            name='category',
            field=models.CharField(
                choices=[
                    ('GENERAL', 'Consulta general'),
                    ('REQUEST', 'Problema con una solicitud'),
                    ('NEW_TRADE', 'Agregar un oficio'),
                    ('ACCOUNT', 'Cuenta o suscripción'),
                    ('APPEAL', 'Apelación de strike'),
                ],
                default='GENERAL',
                max_length=20,
            ),
        ),
        migrations.RunPython(classify_existing_tickets, migrations.RunPython.noop),
    ]
