"""Collects browser inspections for supported portals"""

import argparse
import logging
import time

from sqlalchemy import text

from app.collectors.portal_adapters.registry import get_adapter
from app.collectors.portal_adapters.storage import (
    save_portal_inspection,
)
from app.collectors.portal_sessions.intervention_manager import (
    InterventionManager,
)
from app.collectors.portal_sessions.intervention_storage import (
    InterventionStorage,
)
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)
from app.db.session import engine

logger = logging.getLogger(__name__)

def get_pending_links(limit: int):
    """Returns external links awaiting browser inspection"""

    with engine.connect() as connection:
        rows = connection.execute(
            text(
                """
                SELECT
                    l.id AS external_link_id,
                    l.source_url,
                    l.provider,
                    s.solicitation_number,
                    s.title
                FROM solicitation_external_links l
                JOIN solicitations s
                    ON s.id = l.solicitation_id
                LEFT JOIN solicitation_portal_inspections p
                    ON p.external_link_id = l.id
                WHERE l.provider = 'euna_bonfire'
                    AND s.status = 'open'
                    AND s.due_at > NOW()
                    AND NOT EXIST (
                        SELECT 1
                        FROM portal_manual_interventions i
                        WHERE i.provider = l.provider
                            AND i.portal_hostname = LOWER(
                                substring(
                                    l.source_url
                                    FROM '^https://([^/:?#]+)'
                                )
                            )
                            AND i.status IN (
                                'pending',
                                'in_progress',
                                'dismissed'
                            )
                    )
                    AND (
                        p.external_link_id IS NULL 
                        OR (
                            p.access_status IN (
                                'check_failed',
                                'http_error',
                                'unknown'
                            )
                            AND p.checked_at
                                < NOW() - INTERVAL '24 hours'
                        )
                        OR (
                            p.access_status IN (
                                'captcha_required',
                                'mfa_required',
                                'restricted',
                                'bot_protection',
                                'login_required',
                                'registration_required'
                            )
                            AND EXISTS (
                                SELECT 1
                                FROM portal_manual_interventions i
                                WHERE i.provider = l.provider
                                    AND i.portal_hostname = LOWER(
                                        substring(
                                            l.source_url
                                            FROM '^https://([^/:?#]+)'
                                        )
                                    )
                                    AND i.status = 'resolved'
                                    AND i.resolved_at > p.checked_at
                            )
                        )
                    )
                ORDER BY
                    p.checked_at ASC NULLS FIRST,
                    l.id
                LIMIT :limit
                """
            ),
            {"limit": limit},
        ).mappings().all()

    return rows

def run_collection(limit: int = 5):
    """Inspects a limited batch of procurement links"""

    rows = get_pending_links(limit)

    inspected = 0
    failures = 0

    logger.info(
        "Inspecting %s external procurement links",
        len(rows),
    )

    intervention_storage = InterventionStorage(engine)

    intervention_manager = InterventionManager(
        intervention_storage
    )

    for row in rows:
        adapter = get_adapter(
            row["provider"],
            intervention_manager=intervention_manager,
        )

        if adapter is None:
            continue

        try:
            result = adapter.inspect(
                url=row["source_url"],
                solicitation_number=row["solicitation_number"],
                solicitation_title=row["title"],
            )

            with engine.begin() as connection:
                save_portal_inspection(
                    connection,
                    row["external_link_id"],
                    result,
                )

            inspected += 1

            if result.access_status == "check_failed":
                failures += 1

            logger.info(
                "Link %s: %s",
                row["external_link_id"],
                result.access_status,
            )

            if result.access_status == "bot_protection":
                logger.warning(
                    "Security challenge encountered; "
                    "stopping browser collection"
                )
                break

        except ManualInterventionRequired as exc:
            logger.info(
                "Link %s paused for manual intervention: %as",
                row["external_link_id"],
                exc,
            )
            continue
        
        except Exception:
            failures += 1

            logger.exception(
                "Failed to inspect external link %s",
                row["external_link_id"],
            )

        time.sleep(3)

    return inspected, failures

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--limit",
        type=int,
        default=5,
    )

    args = parser.parse_args()

    if not 1 <= args.limit <= 20:
        parser.error("--limit must be between 1 and 20")

    logging.basicConfig(level=logging.INFO)

    inspected, failures = run_collection(args.limit)

    print("Portal inspection complete")
    print(f"Inspected: {inspected}")
    print(f"Failures: {failures}")

if __name__ == "__main__":
    main()