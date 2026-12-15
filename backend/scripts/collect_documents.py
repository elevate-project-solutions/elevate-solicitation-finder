import argparse
import time
from collections import Counter

from app.collectors.document_acquisition.downloader import (
    ESBD_DOWNLOAD_HOSTS,
    DocumentDownloader,
)
from app.collectors.document_acquisition.models import (
    DownloadStatus,
)
from app.collectors.document_acquisition.repository import (
    get_pending_documents,
)
from app.collectors.document_acquisition.service import (
    DocumentAcquisitionService,
)
from app.collectors.document_acquisition.storage import (
    DocumentFileStorage,
)
from app.collectors.portal_sessions.intervention_manager import (
    InterventionManager,
)
from app.collectors.portal_sessions.intervention_storage import (
    InterventionStorage,
)
from app.config import get_settings
from app.db.session import engine


def run_collection(
    *,
    limit: int,
    intervention_manager,
    dry_run: bool = False,
) -> None:
    settings = get_settings()

    if (
        not dry_run
        and not settings.document_downloads_enabled
    ):
        raise RuntimeError(
            "Document downloads are disabled"
        )

    with engine.connect() as connection:
        candidates = get_pending_documents(
            connection,
            limit=limit,
            max_attempts=(
                settings.document_download_max_attempts
            ),
            min_days_until_deadline=(
                settings.min_days_until_deadline
            ),
        )

    print(
        f"Eligible documents selected: {len(candidates)}"
    )

    if dry_run:
        for candidate in candidates:
            print(
                f"Version {candidate.version_id}: "
                f"{candidate.file_name!r}"
            )

        return

    if intervention_manager is None:
        raise RuntimeError(
            "Manual intervention manager is required"
        )

    storage = DocumentFileStorage(
        settings.document_storage_dir
    )

    max_size_bytes = (
        settings.document_max_size_mb
        * 1024
        * 1024
    )

    downloader = DocumentDownloader(
        storage,
        max_size_bytes=max_size_bytes,
        timeout_seconds=(
            settings.document_download_timeout_seconds
        ),
        intervention_manager=intervention_manager,
        allowed_hosts=ESBD_DOWNLOAD_HOSTS,
    )

    service = DocumentAcquisitionService(
        engine,
        downloader,
        storage,
        enabled=settings.document_downloads_enabled,
        max_size_bytes=max_size_bytes,
        max_attempts=(
            settings.document_download_max_attempts
        ),
    )

    counts = Counter()

    for candidate in candidates:
        result = service.acquire(
            candidate.version_id
        )

        if result is None:
            counts["skipped"] += 1
            continue

        counts[result.status.value] += 1

        print(
            f"Version {result.version_id}: "
            f"{result.status.value}"
        )

        if result.status == DownloadStatus.BLOCKED:
            print(
                "Access restriction detected. "
                "Stopping collection."
            )
            break

        time.sleep(3)

    print("\nCollection summary")

    for status, count in sorted(counts.items()):
        print(f"{status}: {count}")

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Collect solicitation documents"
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

    intervention_manager = None

    if not args.dry_run:
        intervention_storage = InterventionStorage(engine)

        intervention_manager = InterventionManager(
            intervention_storage
        )

    run_collection(
        limit=args.limit,
        intervention_manager=intervention_manager,
        dry_run=args.dry_run,
    )

if __name__ == "__main__":
    main()