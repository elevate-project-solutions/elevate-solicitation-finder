import base64
import hashlib
import io
from dataclasses import replace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from app.collectors.object_storage.models import (
    ObjectCandidate,
    ObjectIntegrityError,
)
from app.collectors.object_storage.s3 import (
    S3ObjectStorage,
)


@pytest.fixture
def object_environment(tmp_path):
    content = b"%PDF-1.7\nSynthetic test\n%%EOF"

    digest = hashlib.sha256(
        content
    ).hexdigest()

    candidate = ObjectCandidate(
        storage_key=(
            f"objects/{digest[:2]}/{digest}.pdf"
        ),
        sha256_hash=digest,
        file_size_bytes=len(content),
        mime_type="application/pdf",
    )

    path = tmp_path / f"{digest}.pdf"
    path.write_bytes(content)
    path.chmod(0o600)

    local_storage = Mock()
    local_storage.get_path.return_value = path

    local_storage.create_temporary_path.return_value = (
        tmp_path / "temporary.part"
    )

    client = Mock()

    client.put_object.return_value = {
        "VersionId": "test-version",
    }

    client.head_object.return_value = {
        "ContentLength": len(content),
        "ContentType": "application/pdf",
        "ChecksumSHA256": base64.b64encode(
            bytes.fromhex(digest)
        ).decode("ascii"),
        "ServerSideEncryption": "AES256",
        "VersionId": "test-version",
    }

    storage = S3ObjectStorage(
        client=client,
        bucket="test-bucket",
        expected_owner="123456789012",
        local_storage=local_storage,
    )

    return storage, candidate, client, content

def test_verified_upload(object_environment):
    storage, candidate, client, _ = (
        object_environment
    )

    result = storage.upload_verified(candidate)

    assert result == "test-version"

    client.put_object.assert_called_once()
    client.head_object.assert_called_once()

    kwargs = client.put_object.call_args.kwargs

    assert kwargs["IfNoneMatch"] == "*"
    assert kwargs["ServerSideEncryption"] == "AES256"
    assert kwargs["Key"] == candidate.storage_key

def test_existing_object_verified(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    client.put_object.side_effect = ClientError(
        {
            "Error": {
                "Code": "PreconditionFailed",
            },
            "ResponseMetadata" : {
                "HTTPStatusCode": 412,
            },
        },
        "PutObject",
    )

    result = storage.upload_verified(candidate)

    assert result == "test-version"
    client.head_object.assert_called_once()

def test_local_checksum_mismatch(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    path = storage.local_storage.get_path(
        candidate.storage_key
    )

    path.write_bytes(
        b"x" * candidate.file_size_bytes
    )

    with pytest.raises(
        ObjectIntegrityError,
        match="Local file checksum mismatch",
    ):
        storage.upload_verified(candidate)

    client.put_object.assert_not_called()

def test_local_size_mismatch(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    modified = replace(
        candidate,
        file_size_bytes=999,
    )

    with pytest.raises(
        ObjectIntegrityError,
        match="Local file size mismatch",
    ):
        storage.upload_verified(modified)

    client.put_object.assert_not_called()

def test_remote_checksum_mismatch(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    client.head_object.return_value[
        "ChecksumSHA256"
    ] = "incorrect-checksum"

    with pytest.raises(
        ObjectIntegrityError,
        match="Remote file checksum mismatch",
    ):
        storage.upload_verified(candidate)

def test_access_denied(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    client.put_object.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDenied",
            },
            "ResponseMetadata": {
                "HTTPStatusCode": 403,
            },
        },
        "PutObject",
    )

    with pytest.raises(ClientError):
        storage.upload_verified(candidate)

    client.head_object.assert_not_called()

def test_versioning_required(
    object_environment,
):
    storage, candidate, client, _ = (
        object_environment
    )

    client.head_object.return_value.pop(
        "VersionId"
    )

    with pytest.raises(
        ObjectIntegrityError,
        match="Object versioning is required",
    ):
        storage.upload_verified(candidate)

def test_materialize(
    object_environment,
):
    storage, candidate, client, content = (
        object_environment
    )

    client.get_object.return_value = {
        "ContentLength": len(content),
        "Body": io.BytesIO(content),
    }

    with storage.materialize(
        candidate,
        "test-version",
    ) as path:
        assert path.exists()
        assert path.read_bytes() == content

    assert not path.exists()

def test_materialize_corrupted(
    object_environment,
):
    storage, candidate, client, content = (
        object_environment
    )

    client.get_object.return_value = {
        "ContentLength": len(content),
        "Body": io.BytesIO(
            b"x" * len(content)
        ),
    }

    with pytest.raises(
        ObjectIntegrityError,
        match="Retrieved object checksum mismatch",
    ):
        with storage.materialize(
            candidate,
            "test-version",
        ):
            pytest.fail(
                "Corrupted object was accepted"
            )

    temporary_path = (
        storage.local_storage
        .create_temporary_path.return_value
    )

    assert not temporary_path.exists()