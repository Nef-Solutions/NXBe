import os

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand

from apps.authentication.models import ProfessionalProfile


class Command(BaseCommand):
    help = 'Encrypts existing verification documents without changing their content.'

    def handle(self, *args, **options):
        encrypted_count = 0
        skipped_count = 0
        for profile in ProfessionalProfile.objects.iterator():
            for field_name in ('id_card_front', 'id_card_back'):
                field = getattr(profile, field_name)
                if not field:
                    continue
                storage = field.storage
                if not hasattr(storage, 'is_encrypted'):
                    skipped_count += 1
                    continue
                if storage.is_encrypted(field.name):
                    skipped_count += 1
                    continue

                original_name = field.name
                root, extension = os.path.splitext(original_name)
                encrypted_name = f'{root}.encrypted{extension}'
                with storage.open(original_name, 'rb') as source:
                    payload = ContentFile(source.read(), name=encrypted_name)
                saved_name = storage.save(encrypted_name, payload)

                setattr(profile, field_name, saved_name)
                profile.save(update_fields=[field_name])
                storage.delete(original_name)
                encrypted_count += 1

        self.stdout.write(self.style.SUCCESS(
            f'Encrypted {encrypted_count} document(s); skipped {skipped_count}.'
        ))