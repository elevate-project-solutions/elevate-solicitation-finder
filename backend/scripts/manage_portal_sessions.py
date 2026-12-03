"""Local administrator CLI for portal session management"""

import argparse

from sqlalchemy import text

from app.collectors.portal_sessions.encryption import (
    SessionKeyManager,
)
from app.collectors.portal_sessions.manager import (
    SessionManager,
    require_active_admin,
)
from app.collectors.portal_sessions.models import (
    PortalSessionError,
)
from app.collectors.portal_sessions.storage import (
    SessionFileStorage,
)
from app.config import get_settings
from app.db.session import engine


def build_manager() -> SessionManager:
    settings = get_settings()

    return SessionManager(
        engine=engine,
        storage=SessionFileStorage(
            settings.portal_session_storage_dir
        ),
        key_manager=SessionKeyManager(
            settings.portal_session_keyring_service
        ),
        enabled=settings.portal_sessions_enabled,
        max_age_hours=(
            settings.portal_session_max_age_hours
        ),
    )

def list_sessions(user_id: int) -> None:
    with engine.connect() as connection:
        require_active_admin(
            connection,
            user_id,
        )

        rows = connection.execute(
            text(
                """
                SELECT
                    id,
                    provider,
                    portal_hostname,
                    account_label,
                    status,
                    automation_authorized,
                    expires_at,
                    last_used_at
                FROM portal_sessions
                WHERE owner_user_id = :user_id
                ORDER BY created_at DESC
                """
            ),
            {"user_id": user_id}
        ).mappings().all()

    if not rows:
        print("No portal sessions found")
        return

    for row in rows:
        print(
            f"ID: {row['id']} | "
            f"Provider: {row['provider']} | "
            f"Host: {row['portal_hostname']} | "
            f"Account: {row['account_label']} | "
            f"Status: {row['status']} | "
            f"Expires: {row['expires_at']}"
        )

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--user-id",
        type=int,
        required=True,
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    commands.add_parser("list")
    commands.add_parser("expire")

    revoke = commands.add_parser("revoke")
    revoke.add_argument(
        "--session-id",
        type=int,
        required=True,
    )

    invalidate = commands.add_parser("invalidate")
    invalidate.add_argument(
        "--session-id",
        type=int,
        required=True,
    )

    args = parser.parse_args()

    try:
        if args.command == "list":
            list_sessions(args.user_id)
            return

        manager = build_manager()

        if args.command == "expire":
            count = manager.expire_sessions(
                user_id=args.user_id
            )

            print(f"Expired sessions: {count}")

        elif args.command == "revoke":
            manager.revoke_session(
                session_id=args.session_id,
                user_id=args.user_id,
            )

            print("Session revoked")

        elif args.command == "invalidate":
            manager.invalidate_session(
                session_id=args.session_id,
                user_id=args.user_id,
            )

            print("Session invalidated")

    except PortalSessionError as exc:
        parser.exit(
            status=1,
            message=f"{exc}\n",
        )

if __name__ == "__main__":
    main()