import stat
from contextlib import contextmanager
from pathlib import Path

from botocore.exceptions import ClientError

from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.object_storage.models import (
    ObjectCandidate,
    ObjectIntegrityError,
)

CHUNK_SIZE = 64 * 1024

class S3ObjectStorage:
    def __init__(
        self,
        client,
        bucket: str,
        expected_owner: str,
        local_storage: DocumentFileStorage,
    ):
        self.client = client
        self.bucket = bucket
        self.expected_owner = expected_owner
        self.local_storage = local_storage

    @staticmethod
    def encode_checksum(sha256_hash: str) -> str:
        return base64.b64encode(
            bytes.fromhex(sha256_hash)
        ).decode("ascii")