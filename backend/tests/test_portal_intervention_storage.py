import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from app.collectors.portal_sessions.intervention import (
    InterventionReason,
    InterventionStatus,
)
from app.collectors.portal_sessions.intervention_storage import (
    InterventionStorage,
)


@pytest.fixture
def intervention_database():
    database_url = os.environ.get("TEST_DATABASE_URL")

    if not database_url:
        pytest.skip("TEST_DATABASE_URL is not configured")

    if database_url.startswith("postgresql://"):
        database_url = database_url.replace(
            "postgresql://",
            "postgresql+psycopg://",
            1,
        )

    engine = create_engine(database_url)

    hostname = f"{uuid4().hex}.bonfirehub.com"

    try:
        yield engine, hostname

    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    DELETE FROM portal_manual_interventions
                    WHERE portal_hostname = :hostname
                    """
                ),
                {"hostname": hostname},
            )

        engine.dispose()

def test_intervention_persistence(intervention_database):
    engine, hostname = intervention_database

    storage = InterventionStorage(engine)

    created = storage.create(
        provider="euna_bonfire",
        portal_hostname=hostname,
        reason=InterventionReason.CAPTCHA_REQUIRED,
    )

    assert created.status == InterventionStatus.PENDING

    retrieved = storage.get_blocking(
        provider="euna_bonfire",
        portal_hostname=hostname,
    )

    assert retrieved is not None
    assert retrieved.id == created.id

def test_duplicate_intervention(intervention_database):
    engine, hostname = intervention_database

    storage = InterventionStorage(engine)

    first = storage.create(
        provider="euna_bonfire",
        portal_hostname=hostname,
        reason=InterventionReason.CAPTCHA_REQUIRED,
    )

    second = storage.create(
        provider="euna_bonfire",
        portal_hostname=hostname,
        reason=InterventionReason.CAPTCHA_REQUIRED,
    )

    assert first.id == second.id

def test_intervention_survives_storage_recreation(
        intervention_database,
):
    engine, hostname = intervention_database

    first_storage = InterventionStorage(engine)

    created = first_storage.create(
        provider="euna_bonfire",
        portal_hostname=hostname,
        reason=InterventionReason.MFA_REQUIRED,
    )

    second_storage = InterventionStorage(engine)

    retrieved = second_storage.get_blocking(
        provider="euna_bonfire",
        portal_hostname=hostname,
    )

    assert retrieved is not None
    assert retrieved.id == created.id

def test_different_hostname_is_not_blocked(
    intervention_database,
):
    engine, hostname = intervention_database

    storage = InterventionStorage(engine)

    storage.create(
        provider="euna_bonfire",
        portal_hostname=hostname,
        reason=InterventionReason.CAPTCHA_REQUIRED,
    )

    assert storage.get_blocking(
        provider="euna_bonfire",
        portal_hostname=f"{uuid4().hex}.bonfirehub.com"
    ) is None