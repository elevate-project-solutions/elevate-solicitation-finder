"""Runs a Bonfire opportunity inspection"""

import argparse
import json
from dataclasses import asdict

from app.collectors.portal_adapters.registry import get_adapter
from app.collectors.portal_sessions.intervention import (
    ManualInterventionRequired,
)
from app.collectors.portal_sessions.intervention_manager import (
    InterventionManager,
)
from app.collectors.portal_sessions.intervention_storage import (
    InterventionStorage,
)
from app.db.session import engine


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("url")
    parser.add_argument("--number")
    parser.add_argument("--title")

    args = parser.parse_args()

    intervention_storage = InterventionStorage(engine)

    intervention_manager = InterventionManager(
        intervention_storage
    )

    adapter = get_adapter(
        "euna_bonfire",
        intervention_manager=intervention_manager,
    )

    if adapter is None:
        raise RuntimeError("Bonfire adapter not registered")

    result = adapter.inspect(
        url=args.url,
        solicitation_number=args.number,
        solicitation_title=args.title,
    )

    print(json.dumps(asdict(result), indent=2))

if __name__ == "__main__":
    main()