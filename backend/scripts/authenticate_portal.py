"""Entry point for provider specific portal authentication"""

import argparse

from app.config import get_settings


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--provider",
        required=True,
    )

    parser.add_argument(
        "--user-id",
        type=int,
        required=True,
    )

    args = parser.parse_args()

    settings = get_settings()

    if not settings.portal_sessions_enabled:
        parser.error(
            "Authorized portal sessions are disabled"
        )

    parser.error(
        f"No verified authentication workflow is "
        f"configured for provider: {args.provider}"
    )

if __name__ == "__main__":
    main()