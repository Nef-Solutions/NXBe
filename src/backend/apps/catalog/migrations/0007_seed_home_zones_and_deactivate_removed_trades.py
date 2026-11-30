from django.db import migrations


HOME_ZONES = (
    'Cocina',
    'Baño',
    'Dormitorio',
    'Living / comedor',
    'Exterior',
    'Otra zona',
)

CATALOG = (
    ('Gasfitería', 'fugas de agua,destapes,grifería,calefont,termo', (
        'Fugas de agua', 'Destapes', 'Grifería y artefactos sanitarios', 'Calefont y termo',
    )),
    ('Electricidad', 'enchufes,tableros eléctricos,iluminación,ventiladores', (
        'Enchufes e interruptores', 'Tableros eléctricos', 'Iluminación', 'Instalación de ventiladores',
    )),
    ('Carpintería', 'muebles,puertas,closets,pisos', (
        'Muebles a medida', 'Reparación de puertas', 'Closets', 'Instalación de pisos',
    )),
    ('Pintura', 'pintura interior,pintura exterior,empastes,impermeabilización', (
        'Pintura interior', 'Pintura exterior', 'Empastes y reparaciones', 'Impermeabilización',
    )),
    ('Maestro multipropósito', 'reparaciones,instalaciones,mantención del hogar', (
        'Reparaciones generales', 'Instalaciones menores', 'Mantención del hogar',
    )),
)

REMOVED_TRADES = (
    'Cuidador de adulto mayor',
    'Niñera',
    'Peluquería a domicilio',
    'Paseador de animales',
    'Peluquería canina',
    'Aseo',
    'Costurera',
    'Decoración',
    'Citófono y videoportero',
    'Guardia',
    'Técnico de consolas',
)


def seed_catalog(apps, schema_editor):
    HomeZone = apps.get_model('catalog', 'HomeZone')
    TradeCategory = apps.get_model('catalog', 'TradeCategory')
    Specialty = apps.get_model('catalog', 'Specialty')
    database = schema_editor.connection.alias

    zones = []
    for name in HOME_ZONES:
        zone, _ = HomeZone.objects.using(database).get_or_create(name=name)
        zones.append(zone)

    for name, keywords, specialties in CATALOG:
        category, _ = TradeCategory.objects.using(database).get_or_create(
            name=name,
            defaults={'keywords': keywords, 'is_active': True},
        )
        category.keywords = keywords
        category.is_active = True
        category.save(update_fields=['keywords', 'is_active'], using=database)
        category.home_zones.add(*zones)
        for specialty_name in specialties:
            Specialty.objects.using(database).get_or_create(
                category=category,
                name=specialty_name,
            )

    TradeCategory.objects.using(database).filter(name__in=REMOVED_TRADES).update(is_active=False)


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0006_tradecategory_is_active'),
    ]

    operations = [
        migrations.RunPython(seed_catalog, migrations.RunPython.noop),
    ]