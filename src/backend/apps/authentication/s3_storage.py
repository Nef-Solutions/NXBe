from storages.backends.s3 import S3Storage

from .storage import EncryptedStorageMixin


class EncryptedPrivateS3Storage(EncryptedStorageMixin, S3Storage):
    pass
