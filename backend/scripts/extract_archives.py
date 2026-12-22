import argparse
from collections import Counter

from app.collectors.archive_extraction.models import (
    MIB,
    ArchiveLimits,
)
from app.collectors.archive_extraction.repository import (
    get_pending_archives,
)
from app.collectors.archive_extraction.service import (
    ArchiveExtractionService,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.config import get_settings
from app.db.session import engine


def run_collection(
    *,
    limit: int,
    dry_run: bool = False,
    version_id: int | None = None,
) -> None:
    settings = get_settings()

    if (
        not dry_run
        and not settings.archive_extraction_enabled
    ):
        raise RuntimeError(
            "Archive extraction is disabled"
        )

    with engine.connect() as connection:
        candidates = get_pending_archives(
            connection,
            limit=limit,
            max_attempts=(
                settings.archive_extraction_max_attempts
            ),
            version_id=version_id,
        )

    print(
        f"Eligible archives selected: {len(candidates)}"
    )

    if dry_run:
        for candidate in candidates:
            print(
                f"Version {candidate.version_id}: "
                f"{candidate.file_name!r}"
            )

        return

    storage = DocumentFileStorage(
        settings.document_storage_dir
    )

    limits = ArchiveLimits(
        max_member_bytes=min(
            100 * MIB,
            settings.document_max_size_mb * MIB,
        ),
    )

    service = ArchiveExtractionService(
        engine,
        storage,
        limits=limits,
        max_archive_bytes=(
            settings.document_max_size_mb * MIB
        ),
        enabled=settings.archive_extraction_enabled,
        max_attempts=(
            settings.archive_extraction_max_attempts
        ),
    )

    counts = Counter()

    stored = 0
    skipped = 0

    for candidate in candidates:
        result = service.extract(
            candidate.version_id
        )

        if result is None:
            counts["skipped"] += 1
            continue

        counts[result.status.value] += 1

        stored += result.documents_stored
        skipped += result.documents_skipped

        print(
            f"Version {result.version_id}: "
            f"{result.status.value} "
            f"({result.documents_stored} stored, "
            f"{result.documents_skipped} skipped)"
        )

        if result.error_message:
            print(f" {result.error_message}")

    print("\nArchive extraction summary")

    for status, count in sorted(counts.items()):
        print(f"{status}: {count}")

    print(f"Documents stored: {stored}")
    print(f"Documents skipped: {skipped}")

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract stored solicitation ZIP archives"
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

    parser.add_argument(
        "--version-id",
        type=int,
        default=None,
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= 20:
        parser.error(
            "Limit must be between 1 and 20"
        )

    if (
        args.version_id is not None
        and args.version_id < 1
    ): 
        parser.error(
            "Version ID must be positive"
        )

    run_collection(
        limit=args.limit,
        dry_run=args.dry_run,
        version_id=args.version_id,
    )

if __name__ == "__main__":
    main()