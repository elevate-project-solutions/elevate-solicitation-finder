import argparse
import subprocess
import time
from collections import Counter
from urllib.parse import urlparse

from app.collectors.addenda.monitor import (
    CheckResult,
    get_candidates,
    is_due,
    record_check,
    refresh_document,
)
from app.collectors.document_acquisition.downloader import (
    ESBD_DOWNLOAD_HOSTS,
    DocumentDownloader,
)
from app.collectors.document_acquisition.storage import DocumentFileStorage
from app.collectors.esbd_attachment_storage import save_esbd_attachments
from app.collectors.esbd_attachments import (
    ESBD_DETAILS_URL,
    collect_esbd_attachments,
)
from app.collectors.esbd_external_links import identify_provider
from app.collectors.external_portal_checker import validate_public_url
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)
from app.collectors.portal_sessions.intervention_manager import InterventionManager
from app.collectors.portal_sessions.intervention_storage import InterventionStorage
from app.config import get_settings
from app.db.session import engine


def discover(connection, row, manager):
    try:
        # Preserve the same public-source and manual-intervention checks.
        manager.require_access_allowed(
            provider=identify_provider(ESBD_DETAILS_URL) or "unknown",
            portal_hostname=urlparse(ESBD_DETAILS_URL).hostname,
        )
        validate_public_url(ESBD_DETAILS_URL)
        attachments = collect_esbd_attachments(row["solicitation_number"])

    except ManualInterventionRequired:
        return CheckResult("blocked", error="Manual intervention required")
    except subprocess.TimeoutExpired:
        return CheckResult("failed", error="Listing timeout", retryable=True)
    except subprocess.CalledProcessError as exc:
        # curl --fail does not expose the exact HTTP status here.
        # Pause on HTTP failures rather than guessing or retrying a challenge.
        return CheckResult(
            "failed",
            error=f"Listing request failed (curl exit {exc.returncode})",
            retryable=exc.returncode in {5, 6, 7, 28, 52, 56},
        )
    except ValueError:
        return CheckResult("failed", error="Invalid listing response")

    saved = save_esbd_attachments(
        connection.connection.dbapi_connection,
        row["solicitation_id"],
        attachments,
    )
    print(
        f"  {saved.addenda_created} new addenda; "
        f"{saved.addendum_documents_linked} new document links; "
        f"{saved.addendum_conflicts} conflicts"
    )
    return CheckResult("success")


def main():
    parser = argparse.ArgumentParser(description="Monitor ESBD addenda")
    parser.add_argument("--phase", choices=["discover", "refresh"], required=True)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    if not 1 <= args.limit <= 20:
        parser.error("Limit must be between 1 and 20")

    settings = get_settings()
    key = "solicitation_id" if args.phase == "discover" else "document_id"

    if not args.apply:
        with engine.connect() as connection:
            rows = get_candidates(
                connection,
                phase=args.phase,
                limit=args.limit,
                min_days=settings.min_days_until_deadline,
            )
        for row in rows:
            print(f"{key} {row[key]}")
        print(f"Preview only: {len(rows)} candidates; no requests or writes")
        return

    if args.phase == "refresh" and not settings.document_downloads_enabled:
        parser.error("Set DOCUMENT_DOWNLOADS_ENABLED=true for live refresh")

    manager = InterventionManager(InterventionStorage(engine))
    storage = DocumentFileStorage(settings.document_storage_dir)
    max_size = settings.document_max_size_mb * 1024 * 1024
    downloader = DocumentDownloader(
        storage,
        max_size_bytes=max_size,
        timeout_seconds=settings.document_download_timeout_seconds,
        intervention_manager=manager,
        allowed_hosts=ESBD_DOWNLOAD_HOSTS,
    )
    counts = Counter()
    for _ in range(args.limit):
        # One transaction per item, using the same row-lock-before-write
        # strategy as document acquisition. A crashed run rolls back.
        with engine.begin() as connection:
            rows = get_candidates(
                connection,
                phase=args.phase,
                limit=1,
                min_days=settings.min_days_until_deadline,
                lock=True,
            )
            if not rows:
                break
            row = rows[0]
            record_id = row[key]

            if not is_due(connection, phase=args.phase, record_id=record_id):
                continue

            if args.phase == "discover":
                result = discover(connection, row, manager)
            else:
                result = refresh_document(
                    connection,
                    document_id=record_id,
                    downloader=downloader,
                    storage=storage,
                    max_size_bytes=max_size,
                )

            if result is None:
                counts["skipped"] += 1
                continue

            record_check(
                connection,
                phase=args.phase,
                record_id=record_id,
                result=result,
                max_attempts=settings.document_download_max_attempts,
            )

        # Report only after the transaction commits.
        counts[result.status] += 1
        print(f"{key} {record_id}: {result.status}")
        if result.error:
            print(f"  {result.error}")
        if result.status in {"blocked", "failed"}:
            print("Stopping this batch to avoid repeated failed requests.")
            break
        time.sleep(3)

    print("Summary")
    for status, count in sorted(counts.items()):
        print(f"{status}: {count}")


if __name__ == "__main__":
    main()
