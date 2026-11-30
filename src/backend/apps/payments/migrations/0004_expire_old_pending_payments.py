from datetime import timedelta

from django.db import migrations
from django.utils import timezone


def fail_expired_payments(apps, schema_editor):
    PaymentTransaction = apps.get_model('payments', 'PaymentTransaction')
    now = timezone.now()
    PaymentTransaction.objects.using(schema_editor.connection.alias).filter(
        status='PENDING',
        created_at__lt=now - timedelta(minutes=30),
    ).update(status='FAILED', updated_at=now)


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0003_professionalsubscriptionplan_and_payment_plan'),
    ]

    operations = [
        migrations.RunPython(fail_expired_payments, migrations.RunPython.noop),
    ]