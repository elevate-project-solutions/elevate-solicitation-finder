import argparse
from collections import Counter

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, ParamValidationError

from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.object_storage.models import (
    ObjectIntegrityError,
)
from app.collectors.object_storage.repository import (
    get_pending_objects,
    record_object_result,
)
from app.collectors.object_storage.s3 import (
    S3ObjectStorage,
)
from app.config import get_settings
from app.db.session import engine


def run_collection(
    *,
    limit: int,
    dry_run: bool,
) -> None:
    settings = get_settings()

    if not dry_run:
        if not settings.object_storage_enabled:
            raise RuntimeError(
                "Object storage is disabled"
            )

        if not settings.object_storage_bucket:
            raise RuntimeError(
                "Object storage bucket is not configured"
            )

        owner = settings.object_storage_expected_owner

        if len(owner) != 12 or not owner.isdigit():
            raise RuntimeError(
                "AWS account ID must contain 12 digits"
            )

    bucket = (
        settings.object_storage_bucket
        or "unconfigured-dry-run"
    )

    with engine.connect() as connection:
        candidates = get_pending_objects(
            connection,
            bucket=bucket,
            limit=limit,
            max_attempts=(
                settings.object_storage_max_attempts
            ),
        )

    print(
        f"Eligible objects selected: {len(candidates)}"
    )

    if dry_run:
        for candidate in candidates:
            print(
                candidate.storage_key,
                candidate.file_size_bytes,
                candidate.mime_type,
            )

        return

    if not candidates:
        return

    session = boto3.Session(
        profile_name=(
            settings.object_storage_aws_profile or None
        ),
        region_name=settings.object_storage_region,
    )

    client = session.client(
        "s3",
        config=Config(
            connect_timeout=10,
            read_timeout=60,
            retries={
                "mode": "standard",
                "total_max_attempts": 3,
            },
        ),
    )

    storage = S3ObjectStorage(
        client=client,
        bucket=bucket,
        expected_owner=(
            settings.object_storage_expected_owner
        ),
        local_storage=DocumentFileStorage(
            settings.document_storage_dir
        ),
    )

    counts = Counter()

    for candidate in candidates:
        try:
            version_id = storage.upload_verified(
                candidate
            )

        except (
            ObjectIntegrityError,
            OSError,
            ClientError,
            BotoCoreError,
        ) as exc:
            if isinstance(exc, ParamValidationError):
                error = "ParamValidationError"
                print(f"AWS paramete validation details: {exc}")

            elif isinstance(exc, ObjectIntegrityError):
                error = str(exc)

            elif isinstance(exc, ClientError):
                error = str(
                    exc.response.get("Error", {}).get(
                        "Code",
                        "ClientError",
                    )
                )

            else:
                error = type(exc).__name__

            with engine.begin() as connection:
                record_object_result(
                    connection,
                    bucket=bucket,
                    candidate=candidate,
                    status="failed",
                    error_message=error,
                )

            counts["failed"] += 1

            print(
                f"Failed: {candidate.storage_key}"
            )
            print(f" {error}")

            continue

        with engine.begin() as connection:
            record_object_result(
                connection,
                bucket=bucket,
                candidate=candidate,
                status="verified",
                remote_version_id=version_id,
            )

        counts["verified"] += 1

        print(
            f"Verified: {candidate.storage_key}"
        )

    print("\nObject storage summary")

    for status, count in counts.items():
        print(f"{status}: {count}")

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Synchronize original documents "
            "to private object storage"
        )
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=5,
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= 20:
        parser.error(
            "Limit must be between 1 and 20"
        )

    run_collection(
        limit=args.limit,
        dry_run=args.dry_run,
    )

if __name__ == "__main__":
    main()