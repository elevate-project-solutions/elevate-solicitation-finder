"""Manages portal manual interventions"""

import argparse

from app.collectors.portal_sessions.intervention_resolution import (
    InterventionResolutionService,
)
from app.collectors.portal_sessions.intervention_storage import (
    InterventionStorage,
)
from app.db.session import engine


def main():
    parser = argparse.ArgumentParser(
        description="Manages portal manual intervention"
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    commands.add_parser("list")

    for command in ("start", "dimsiss", "reopen"):
        subparser = commands.add_parser(command)

        subparser.add_argument(
            "--intervention-id",
            type=int,
            required=True,
        )

    args = parser.parse_args()

    storage = InterventionStorage(engine)
    service = InterventionResolutionService(engine)

    if args.command == "list":
        interventions = storage.list_blocking()

        if not interventions:
            print("No blocking interventions.")
            return

        for intervention in interventions:
            print(
                f"ID: {intervention.id} | "
                f"Provider: {intervention.provider} | "
                f"Hostname: {intervention.portal_hostname} | "
                f"Reason: {intervention.reason.value} | "
                f"Status {intervention.status.value} | "
            )

        return

    actions = {
        "start": service.start,
        "dismiss": service.dismiss,
        "reopen": service.reopen,
    }

    actions[args.command](
        intervention_id=args.intervention_id,
        user_id=args.user_id
    )

    print("Intervention updated successfully")

if __name__ == "__main__":
    main()