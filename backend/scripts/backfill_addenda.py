import argparse
from collections import Counter

from sqlalchemy import text

from app.collectors.addenda.classification import classify_addendum
from app.collectors.addenda.repository import register_addendum
from app.db.session import engine

CANDIDATES = text("""
    SELECT sd.id AS document_id, sd.solicitation_id, sd.title, dv.file_name
    FROM solicitation_documents sd
    JOIN solicitations s ON s.id = sd.solicitation_id
    JOIN LATERAL (
        SELECT file_name, source_url
        FROM document_versions
        WHERE document_id = sd.id
        ORDER BY version_number DESC
        LIMIT 1
    ) dv ON TRUE
    WHERE s.source = 'texas_esbd'
        AND sd.source_file_id IS NOT NULL
        AND sd.source_file_id NOT LIKE 'archive:%'
        AND (
            dv.source_url LIKE 'https://www.txsmartbuy.gov/%'
            OR dv.source_url LIKE 'https://txsmartbuy.gov/%'
        )
    ORDER BY sd.solicitation_id, sd.id
""")


def main():
    parser = argparse.ArgumentParser(description="Classify stored ESBD metadata")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    with engine.connect() as connection:
        rows = connection.execute(CANDIDATES).mappings().all()

    counts = Counter()
    for row in rows:
        match = classify_addendum(row["title"], row["file_name"])
        if match is None:
            continue
        counts["candidates"] += 1
        print(f"Document {row['document_id']}: addendum {match.number}")

        if args.apply:
            with engine.begin() as connection:
                with connection.connection.dbapi_connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT id FROM solicitations WHERE id = %s FOR UPDATE",
                        (row["solicitation_id"],),
                    )
                    if cursor.fetchone() is None:
                        continue
                    # Re-read after locking, rather than classifying stale titles.
                    cursor.execute(
                        """
                        SELECT sd.title, dv.file_name
                        FROM solicitation_documents sd
                        JOIN LATERAL (
                            SELECT file_name
                            FROM document_versions
                            WHERE document_id = sd.id
                            ORDER BY version_number DESC LIMIT 1
                        ) dv ON TRUE
                        WHERE sd.id = %s AND sd.solicitation_id = %s
                        """,
                        (row["document_id"], row["solicitation_id"]),
                    )
                    current = cursor.fetchone()
                    if current is None:
                        continue
                    result = register_addendum(
                        cursor,
                        solicitation_id=row["solicitation_id"],
                        document_id=row["document_id"],
                        title=current[0],
                        filename=current[1],
                    )
                    counts["created"] += result.created
                    counts["linked"] += result.linked
                    counts["conflicts"] += result.conflict

    print("Applied" if args.apply else "Preview only; no database changes")
    for key, value in sorted(counts.items()):
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
