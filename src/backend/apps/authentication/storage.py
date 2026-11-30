import base64
import hashlib

from django.conf import settings
from django.core.files.storage import FileSystemStorage


class EncryptedStorageMixin:
    marker = b'OVL1:'

    def _cipher(self):
        from cryptography.fernet import Fernet

        key_source = settings.PRIVATE_MEDIA_ENCRYPTION_KEY or settings.SECRET_KEY
        key = base64.urlsafe_b64encode(hashlib.sha256(key_source.encode('utf-8')).digest())
        return Fernet(key)

    def _save(self, name, content):
        raw_content = b''.join(content.chunks())
        encrypted = self.marker + self._cipher().encrypt(raw_content)
        from django.core.files.base import ContentFile
        return super()._save(name, ContentFile(encrypted, name=name))

    def _open(self, name, mode='rb'):
        from django.core.files.base import ContentFile

        with super()._open(name, mode) as stored_file:
            encrypted = stored_file.read()
        if encrypted.startswith(self.marker):
            encrypted = self._cipher().decrypt(encrypted[len(self.marker):])
        return ContentFile(encrypted, name=name)

    def is_encrypted(self, name):
        with super()._open(name, 'rb') as stored_file:
            return stored_file.read(len(self.marker)) == self.marker


class EncryptedPrivateFileSystemStorage(EncryptedStorageMixin, FileSystemStorage):
    pass


def _build_private_verification_storage():
    """Keep identity documents encrypted and inaccessible by public URL."""
    if settings.S3_PRIVATE_BUCKET:
        from storages.backends.s3 import S3Storage

        class EncryptedPrivateS3Storage(EncryptedStorageMixin, S3Storage):
            pass

        return EncryptedPrivateS3Storage(
            bucket_name=settings.S3_PRIVATE_BUCKET,
            querystring_auth=True,
        )
    return EncryptedPrivateFileSystemStorage(
        location=settings.PRIVATE_MEDIA_ROOT,
        base_url=None,
    )


private_verification_storage = _build_private_verification_storage()
