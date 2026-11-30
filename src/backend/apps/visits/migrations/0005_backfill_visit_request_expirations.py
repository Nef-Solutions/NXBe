from datetime import timedelta

from django.db import migrations


def backfill_expiration_dates(apps, schema_editor):
    VisitRequest = apps.get_model('visits', 'VisitRequest')
    visits = VisitRequest.objects.using(schema_editor.connection.alias)
    pending = []
    for visit in visits.filter(expires_at__isnull=True).iterator():
        visit.expires_at = visit.created_at + timedelta(days=30)
        pending.append(visit)
        if len(pending) == 1000:
            visits.bulk_update(pending, ['expires_at'])
            pending.clear()
    if pending:
        visits.bulk_update(pending, ['expires_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('visits', '0004_seed_safety_resources'),
    ]

    operations = [
        migrations.RunPython(backfill_expiration_dates, migrations.RunPython.noop),
    ]
