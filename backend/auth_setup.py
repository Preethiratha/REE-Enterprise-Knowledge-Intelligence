"""Secure, local bootstrap for the first REE administrator account."""

import argparse
import getpass
from backend.database import get_connection, initialize_database
from backend.services.auth_service import (
    AuthError,
    active_administrator_exists,
    activate_pending_account,
    create_first_administrator,
    import_legacy_profile_for_first_admin,
)


def _legacy_profile():
    initialize_database()
    connection = get_connection()
    try:
        row = connection.execute(
            "SELECT name,email,department,job_title FROM workspace_profile WHERE id=1"
        ).fetchone()
        return dict(row) if row else None
    finally:
        connection.close()


def create_admin(import_legacy: bool = False) -> int:
    initialize_database()
    if active_administrator_exists():
        print("An active administrator already exists. Use the authenticated admin console to manage accounts.")
        return 1
    legacy = _legacy_profile() if import_legacy else None
    if legacy:
        name = legacy["name"]
        department = legacy["department"] or ""
        job_title = legacy["job_title"] or "Administrator"
        print("The existing Preethi workspace profile will be copied to this explicitly created administrator account.")
        print("Its saved job title does not determine this account's role.")
    else:
        name = input("Administrator full name: ").strip()
        department = input("Department (optional): ").strip()
        job_title = "Administrator"

    email = input("Administrator email address: ").strip()
    password = getpass.getpass("Administrator password (12+ characters): ")
    confirmation = getpass.getpass("Confirm administrator password: ")
    if password != confirmation:
        print("Passwords did not match. No account was created.")
        return 2

    try:
        user = create_first_administrator(name, email, password, department, job_title)
        if import_legacy:
            import_legacy_profile_for_first_admin(user["id"])
        print(f"Created the first administrator account for {user['email']}.")
        return 0
    except AuthError as error:
        print(f"Setup failed ({error.code}): {error.message}")
        return 1


def activate_existing_pending_account() -> int:
    """One-time local activation for accounts registered under the old policy."""
    email = input("Existing account email address: ").strip()
    password = getpass.getpass("Existing account password: ")
    try:
        user = activate_pending_account(email, password)
        print(f"Activated the existing standard account for {user['email']}.")
        print("Its existing role was preserved. Suspended accounts cannot use this procedure.")
        return 0
    except AuthError as error:
        print(f"Activation failed ({error.code}): {error.message}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Create REE's first administrator locally.")
    parser.add_argument("command", choices=["create-admin", "activate-pending"])
    parser.add_argument(
        "--import-legacy-profile",
        action="store_true",
        help="Copy the existing Preethi workspace display fields into the new admin profile.",
    )
    args = parser.parse_args()
    if args.command == "activate-pending":
        return activate_existing_pending_account()
    return create_admin(import_legacy=args.import_legacy_profile)


if __name__ == "__main__":
    raise SystemExit(main())
