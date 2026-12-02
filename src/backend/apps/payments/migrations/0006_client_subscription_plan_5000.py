from django.db import migrations


CLIENT_PLAN_CODE = 'client-monthly'


def create_client_plan(apps, schema_editor):
    """La suscripción pasa a pagarla el usuario (cliente) y baja a $5.000 CLP."""
    Plan = apps.get_model('payments', 'ProfessionalSubscriptionPlan')
    # Solo puede haber un plan activo: primero se desactiva el plan profesional.
    Plan.objects.filter(is_active=True).exclude(code=CLIENT_PLAN_CODE).update(is_active=False)
    plan, _ = Plan.objects.get_or_create(
        code=CLIENT_PLAN_CODE,
        defaults={
            'name': 'Suscripción mensual de usuario',
            'amount': 5000,
            'duration_months': 1,
            'is_active': True,
        },
    )
    if not plan.is_active or plan.amount != 5000:
        plan.is_active = True
        plan.amount = 5000
        plan.save(update_fields=['is_active', 'amount', 'updated_at'])


def restore_professional_plan(apps, schema_editor):
    Plan = apps.get_model('payments', 'ProfessionalSubscriptionPlan')
    Plan.objects.filter(code=CLIENT_PLAN_CODE).update(is_active=False)
    Plan.objects.filter(code='professional-monthly').update(is_active=True)


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0005_remove_paymenttransaction_payment_has_exactly_one_target_and_more'),
    ]

    operations = [
        migrations.RunPython(create_client_plan, restore_professional_plan),
    ]
