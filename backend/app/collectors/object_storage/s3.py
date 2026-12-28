import base64
import hashlib
import os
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

    def upload_verified(
        self,
        candidate: ObjectCandidate
    ) -> str:
        self.local_storage.initialize()

        path = self.local_storage.get_path(
            candidate.storage_key
        )

        if path.stem != candidate.sha256_hash:
            raise ObjectIntegrityError(
                "Storage key does not match checksums"
            )

        if candidate.file_size_bytes <= 0:
            raise ObjectIntegrityError(
                "Invalid document size"
            )

        expected_checksum = self.encode_checksum(
            candidate.sha256_hash
        )

        fd = os.open(
            path,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )

        uploaded_version = None

        with os.fdopen(fd, "rb") as file:
            metadata= os.fstat(file.fileno())

            if not stat.S_ISREG(metadata.st_mode):
                raise ObjectIntegrityError(
                    "Stored object is not a regular file"
                )

            if (
                metadata.st_uid != os.getuid()
                or metadata.st_mode & 0o077
            ):
                raise ObjectIntegrityError(
                    "Unsafe local file permissions"
                )

            if (
                metadata.st_size
                != candidate.file_size_bytes
            ):
                raise ObjectIntegrityError(
                    "Local file size mismatch"
                )

            digest = hashlib.sha256()

            while chunk := file.read(CHUNK_SIZE):
                digest.update(chunk)

            if (
                digest.hexdigest()
                != candidate.sha256_hash
            ):
                raise ObjectIntegrityError(
                    "Local file checksum mismatch"
                )

            file.seek(0)

            try:
                response = self.client.put_object(
                    Bucket=self.bucket,
                    Key=candidate.storage_key,
                    Body=file,
                    ContentLength=candidate.file_size_bytes,
                    ContentType=candidate.mime_type,
                    ChecksumAlgorithm="SHA256",
                    ChecksumSHA256=expected_checksum,
                    IfNoneMatch="*",
                    ServerSideEncryption="AES256",
                    ExpectedBucketOwner=self.expected_owner,
                )

                uploaded_version = response.get(
                    "VersionId"
                )

            except ClientError as exc:
                status = exc.response.get(
                    "ResponseMetadata", {}
                ).get("HTTPStatusCode")

                if status != 412:
                    raise

        request = {
            "Bucket": self.bucket,
            "Key": candidate.storage_key,
            "ChecksumMode": "ENABLED",
            "ExpectedBucketOwner": self.expected_owner,
        }

        if uploaded_version:
            request["VersionID"] = uploaded_version

        remote = self.client.head_object(
            **request
        )

        if (
            remote.get("ContentLength")
            != candidate.file_size_bytes
        ):
            raise ObjectIntegrityError(
                "Remote file size mismatch"
            )

        if (
            remote.get("ChecksumSHA256")
            != expected_checksum
        ):
            raise ObjectIntegrityError(
                "Remote file checksum mismatch"
            )

        if (
            remote.get("ContentType")
            != candidate.mime_type
        ):
            raise ObjectIntegrityError(
                "Remote MIME type mismatch"
            )

        if (
            remote.get("ServerSideEncryption")
            != "AES256"
        ):
            raise ObjectIntegrityError(
                "Remote encryption verification failed"
            )

        version_id = remote.get("VersionId")

        if not version_id or version_id == "null":
            raise ObjectIntegrityError(
                "Object versioning is required"
            )

        return version_id

    @contextmanager
    def materialize(
        self,
        candidate: ObjectCandidate,
        version_id: str,
    ):
        """Retrieve an original object into a temporary file"""

        self.local_storage.initialize()

        temporary_path = Path(
            self.local_storage.create_temporary_path()
        )

        body = None

        try:
            response = self.client.get_object(
                Bucket=self.bucket,
                Key=candidate.storage_key,
                VersionId=version_id,
                ExpectedBucketOwner=self.expected_owner,
            )

            body = response["Body"]

            if (
                response.get("ContentLength")
                != candidate.file_size_bytes
            ): 
                raise ObjectIntegrityError(
                    "Retrieved object size mismatch"
                )

            digest = hashlib.sha256()
            total_bytes = 0

            with temporary_path.open("wb") as file:
                while chunk := body.read(CHUNK_SIZE):
                    total_bytes += len(chunk)

                    if (
                        total_bytes
                        > candidate.file_size_bytes
                    ):
                        raise ObjectIntegrityError(
                            "Object exceeds expected size"
                        )

                    file.write(chunk)
                    digest.update(chunk)

            if total_bytes != candidate.file_size_bytes:
                raise ObjectIntegrityError(
                    "Incomplete object retrieval"
                )

            if (
                digest.hexdigest()
                != candidate.sha256_hash
            ):
                raise ObjectIntegrityError(
                    "Retrieved object checksum mismatch"
                )

            yield temporary_path

        finally:
            try:
                if body is not None:
                    body.close()
            finally:
                temporary_path.unlink(missing_ok=True)