from dataclasses import dataclass

from app.collectors.addenda.classification import classify_addendum


@dataclass(frozen=True)
class AssociationResult:
    created: bool = False
    linked: bool = False
    conflict: bool = False


def register_addendum(
    cursor,
    *,
    solicitation_id: int,
    document_id: int,
    title: str,
    filename: str,
) -> AssociationResult:
    """Caller holds the solicitation row lock in the same transaction."""
    match = classify_addendum(title, filename)
    if match is None:
        return AssociationResult()

    cursor.execute(
        """
        SELECT id
        FROM solicitation_documents
        WHERE id = %s AND solicitation_id = %s
        FOR UPDATE
        """,
        (document_id, solicitation_id),
    )
    if cursor.fetchone() is None:
        raise ValueError("Document does not belong to solicitation")

    # Never silently reassign a document to a different addendum number.
    cursor.execute(
        """
        SELECT a.solicitation_id, a.addendum_number
        FROM addendum_documents ad
        JOIN solicitation_addenda a ON a.id = ad.addendum_id
        WHERE ad.document_id = %s
        """,
        (document_id,),
    )
    if any(
        owner_id != solicitation_id or number != match.number
        for owner_id, number in cursor.fetchall()
    ):
        return AssociationResult(conflict=True)

    cursor.execute(
        """
        INSERT INTO solicitation_addenda (
            solicitation_id, addendum_number, title
        )
        VALUES (%s, %s, %s)
        ON CONFLICT (solicitation_id, addendum_number)
        DO NOTHING
        RETURNING id
        """,
        (
            solicitation_id,
            match.number,
            f"Addendum {match.number}",
        ),
    )
    row = cursor.fetchone()
    created = row is not None
    if row is None:
        cursor.execute(
            """
            SELECT id
            FROM solicitation_addenda
            WHERE solicitation_id = %s AND addendum_number = %s
            """,
            (solicitation_id, match.number),
        )
        row = cursor.fetchone()
    addendum_id = row[0]

    cursor.execute(
        """
        INSERT INTO addendum_documents (addendum_id, document_id)
        VALUES (%s, %s)
        ON CONFLICT (addendum_id, document_id)
        DO NOTHING
        RETURNING document_id
        """,
        (addendum_id, document_id),
    )
    linked = cursor.fetchone() is not None

    if match.primary:
        cursor.execute(
            """
            UPDATE solicitation_documents
            SET document_type = 'addendum'
            WHERE id = %s AND document_type = 'other'
            """,
            (document_id,),
        )

    return AssociationResult(created=created, linked=linked)
