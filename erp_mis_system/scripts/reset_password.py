"""Interactive password reset for an existing local account.

Operator tool: resets the password of an existing user against the database
configured by DATABASE_URL/.env. It never creates accounts, never prints or
echoes passwords, and requires the new password twice with the standard
strength policy (12+ characters, three character groups).

Usage (from the project directory):
    python scripts/reset_password.py admin
    python scripts/reset_password.py admin --force-change
"""
import argparse
import getpass
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import AuditLog, User  # noqa: E402
from app.utils.audit import log_action  # noqa: E402
from app.utils.validators import strong_enough  # noqa: E402


def reset_password(app, username, new_password, force_change=False):
    """Reset an existing user's password. Returns the affected User.

    Raises ValueError for unknown users, weak passwords, or disabled
    accounts; commits the change plus an audit-log entry.
    """
    with app.app_context():
        user = db.session.scalar(db.select(User).where(User.username == username))
        if user is None:
            raise ValueError(f"Unknown user '{username}'; this tool cannot create accounts.")
        if user.status != "active":
            raise ValueError(f"User '{username}' has status '{user.status}'; enable the account first.")
        if not strong_enough(new_password):
            raise ValueError(
                "New password must be at least 12 characters and use at least "
                "three character groups (lowercase, uppercase, digits, symbols)."
            )
        user.set_password(new_password)
        user.must_change_password = bool(force_change)
        log_action(
            None,
            "user.password_reset",
            "user",
            user.id,
            {"by": "scripts/reset_password.py"},
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def _prompt_password(show=False):
    if show:
        first = input("New password (visible): ")
        second = input("Repeat it (visible): ")
    else:
        first = getpass.getpass("New password (hidden): ")
        second = getpass.getpass("Repeat it (hidden): ")
    if first != second:
        raise ValueError("The two entries do not match.")
    return first


def main():
    parser = argparse.ArgumentParser(description="Reset an existing user's password.")
    parser.add_argument("username", help="Exact username of the account to reset")
    parser.add_argument(
        "--show",
        action="store_true",
        help="Type the password visibly instead of blind typing",
    )
    parser.add_argument(
        "--force-change",
        action="store_true",
        help="Force the user to change this password at next sign-in",
    )
    args = parser.parse_args()

    app = create_app()
    username = args.username.strip()
    print(f"One-time reset of '{username}' against the configured DATABASE_URL "
          "(interactive prompt is hidden; the password never appears in chat or logs).")
    try:
        password = _prompt_password(show=args.show)
        user_id = reset_password(app, username, password, force_change=args.force_change)
    except ValueError as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
    print(f"OK: password updated for user id {user_id} ({username}).")


if __name__ == "__main__":
    main()
