from datetime import timedelta

from django.db import migrations


def backfill_visit_values(apps, schema_editor):
    VisitRequest = apps.get_model('visits', 'VisitRequest')
    Rating = apps.get_model('visits', 'Rating')
    ProfessionalTrade = apps.get_model('catalog', 'ProfessionalTrade')
    database = schema_editor.connection.alias

    visits = VisitRequest.objects.using(database).select_related('specialty')
    for visit in visits.iterator():
        changed = []
        if visit.expires_at is None or (
            visit.status == 'PENDING'
            and visit.expires_at > visit.created_at + timedelta(hours=72)
        ):
            visit.expires_at = visit.created_at + timedelta(hours=72)
            changed.append('expires_at')
        if visit.trade_id is None and visit.specialty_id:
            trade = ProfessionalTrade.objects.using(database).filter(
                professional_id=visit.professional_id,
                category_id=visit.specialty.category_id,
            ).first()
            if trade:
                visit.trade_id = trade.pk
                changed.append('trade')
        if changed:
            VisitRequest.objects.using(database).filter(pk=visit.pk).update(
                **{field: getattr(visit, f'{field}_id') if field == 'trade' else getattr(visit, field)
                   for field in changed}
            )

    ratings = Rating.objects.using(database).filter(
        trade__isnull=True,
        target_id__isnull=False,
    ).select_related('visit__professional')
    for rating in ratings.iterator():
        if rating.target_id == rating.visit.professional.user_id and rating.visit.trade_id:
            Rating.objects.using(database).filter(pk=rating.pk).update(
                trade_id=rating.visit.trade_id,
            )


class Migration(migrations.Migration):

    dependencies = [
        ('visits', '0006_aftersalesclaim_admin_message_visitrequest_trade_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_visit_values, migrations.RunPython.noop),
    ]