import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0011_alter_user_managers_user_contact_preference_and_more'),
    ]

    operations = [
        migrations.AlterField(
            model_name='professionalprofile',
            name='visit_fee',
            field=models.DecimalField(
                decimal_places=0,
                default=0,
                help_text='Monto en pesos chilenos que el cliente paga directamente al profesional, fuera de Overol.',
                max_digits=10,
                validators=[
                    django.core.validators.MinValueValidator(0),
                    django.core.validators.MaxValueValidator(1000000),
                ],
                verbose_name='Tarifa de visita ($CLP)',
            ),
        ),
    ]
