import argparse
import time

from sqlalchemy import text

from app.collectors.esbd_attachment_storage import (
    save_esbd_attachments,
)
from app.collectors.esbd_attachments import collect_esbd_attachments
from app.db.session import engine


def run_collection(
    *,
    limit: int,
    dry_run: bool,
    missing_only: bool,
    after_id: int,
) -> None:
    with engine.connect() as connection:
        result = connection.execute(
            text("""
                SELECT
                    s.id,
                    s.solicitation_number
                FROM solicitations s
                
                WHERE s.source = 'texas_esbd'
                    AND LOWER(TRIM(s.status))
                        IN ('open', 'unknown')
                    AND s.due_at >
                        NOW() + INTERVAL '30 days'
                    AND s.solicitation_number IS NOT NULL
                    AND s.id > :after_id
                    
                    AND (
                        NOT :missing_only
                        OR NOT EXISTS (
                            SELECT 1
                            FROM solicitation_documents sd
                            WHERE sd.solicitation_id = s.id
                        )
                    )
                
                ORDER BY s.id
                LIMIT :limit
            """),
            {
                "limit": limit,
                "missing_only": missing_only,
                "after_id": after_id,
            },
        )

        solicitations = result.fetchall()

    print(
        f"Solicitations to check: {len(solicitations)}"
    )

    if dry_run:
        for solicitation_id, solicitation_number in solicitations:
            print(
                f"ID {solicitation_id}: "
                f"{solicitation_number}"
            )

        if solicitations:
            print(
                f"Last selected ID: {solicitations[-1][0]}"
            )

        return

    total_created = 0
    total_updated = 0
    total_failed = 0

    for soliciation_id, solicitation_number in solicitations:
        try:
            attachments = collect_esbd_attachments(
                solicitation_number
            )

            with engine.begin() as connection:
                result = save_esbd_attachments(
                    connection.connection.dbapi_connection,
                    soliciation_id,
                    attachments,
                )

            total_created += result.created
            total_updated += result.updated

            print(
                f"ID {soliciation_id} "
                f"({solicitation_number}): "
                f"{len(attachments)} attachments, "
                f"{result.created} new"
            )

        except Exception as exc:
            total_failed += 1

            print(
                f"ERROR {solicitation_number}: {exc}"
            )

        time.sleep(1)

    print()
    print("Collection complete")
    print(f"New documents: {total_created}")
    print(f"Updated documents: {total_updated}")
    print(f"Failed solicitations: {total_failed}")

    if solicitations:
        print(
            f"Last selected ID: {solicitations[-1][0]}"
        )

def main():
    parser = argparse.ArgumentParser(
        description="Discover ESBD solicitation attachments"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=10,
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
    )

    parser.add_argument(
        "--missing-only",
        action="store_true",
    )

    parser.add_argument(
        "--after-id",
        type=int,
        default=0,
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= 20:
        parser.error(
            "Limit must be between 1 and 20"
        )

    if args.after_id < 0:
        parser.error(
            "After ID cannot be negative"
        )

    run_collection(
        limit=args.limit,
        dry_run=args.dry_run,
        missing_only=args.missing_only,
        after_id=args.after_id,
    )

if __name__ == "__main__":
    main()