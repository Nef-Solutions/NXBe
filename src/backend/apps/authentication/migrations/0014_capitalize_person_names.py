"""Deja los nombres y apellidos ya guardados con mayúscula inicial en cada palabra
(«nefi apablaza» → «Nefi Apablaza»). Los nuevos ya se guardan así (sanitize_person_name).

La regla se copia aquí para que la migración no cambie si después cambia el código."""

from django.db import migrations

PARTICLES = {'de', 'del', 'la', 'las', 'los', 'y', 'e'}


def _capitalize(name):
    words = []
    for i, word in enumerate((name or '').split()):
        lower = word.lower()
        if i > 0 and lower in PARTICLES:
            words.append(lower)
            continue
        parts = lower.split("'")
        out = [parts[0][:1].upper() + parts[0][1:]]
        for part in parts[1:]:
            out.append(part[:1].upper() + part[1:] if len(out[-1]) == 1 else part)
        words.append("'".join(out))
    return ' '.join(words)


def capitalize_names(apps, schema_editor):
    User = apps.get_model('authentication', 'User')
    for user in User.objects.only('id', 'first_name', 'last_name').iterator():
        first, last = _capitalize(user.first_name), _capitalize(user.last_name)
        if (first, last) != (user.first_name, user.last_name):
            # update(): sin pasar por save()/full_clean() de cuentas antiguas
            User.objects.filter(pk=user.pk).update(first_name=first, last_name=last)


class Migration(migrations.Migration):

    dependencies = [
        ('authentication', '0013_professionalprofile_accepts_urgent_and_more'),
    ]

    operations = [
        migrations.RunPython(capitalize_names, migrations.RunPython.noop),
    ]
