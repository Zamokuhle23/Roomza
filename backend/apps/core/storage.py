"""Private file storage for identity documents and WhatsApp media.

Files are written outside the public MEDIA_ROOT tree and never expose a URL.
In production, mount this location on encrypted private object storage
(e.g. a private S3/GCS bucket) or replace the storage class with a private
object-store backend.
"""

from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateDocumentStorage(FileSystemStorage):
    def __init__(self):
        location = Path(getattr(settings, "PRIVATE_MEDIA_ROOT", Path(settings.BASE_DIR) / "private_media"))
        super().__init__(location=str(location), base_url=None)

    def url(self, name):
        raise ValueError("Private documents do not have a public URL. Use an authorised download view.")


private_storage = PrivateDocumentStorage()
