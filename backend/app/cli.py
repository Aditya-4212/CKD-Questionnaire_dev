"""Server administration from the command line (run from the backend folder, or inside the Docker container).

    python -m app.cli migrate                      create or upgrade the database schema
    python -m app.cli create-admin <username>      add an administrator (asks for the password)
    python -m app.cli reset-password <username>    set a new password and sign the account out everywhere
    python -m app.cli list-users

In Docker:  docker compose exec app python -m app.cli create-admin admin
(The browser's "first administrator" form works only on the computer running the server, which is never true for a
container, so on a server the first administrator is made here.)
"""
import argparse
import getpass
import os
import sys

from . import auth, config
from .database import SessionLocal, migrate
from .models import User


def ask_password() -> str:
    password = os.environ.get("CKD_NEW_PASSWORD")  # for scripted setups; prefer the prompt
    if password is None:
        password = getpass.getpass("New password (at least 8 characters): ")
        if getpass.getpass("Repeat it: ") != password:
            sys.exit("The two passwords differ. Nothing changed.")
    if len(password) < 8:
        sys.exit("The password must be at least 8 characters. Nothing changed.")
    return password


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="create or upgrade the database schema")
    add = sub.add_parser("create-admin", help="add an administrator")
    add.add_argument("username")
    add.add_argument("--full-name", default="")
    reset = sub.add_parser("reset-password", help="set a new password for any account")
    reset.add_argument("username")
    sub.add_parser("list-users", help="list accounts")
    args = parser.parse_args(argv)

    migrate()
    if args.command == "migrate":
        print(f"Database is up to date ({config.DB_URL.split('@')[-1] if '@' in config.DB_URL else config.DB_URL}).")
        return 0
    with SessionLocal() as db:
        if args.command == "list-users":
            for u in db.query(User).order_by(User.role, User.username):
                if u.username != config.LOCAL_ADMIN:
                    print(f"{u.username:24} {u.role:6} {'active' if u.active else 'deactivated'}  {u.full_name}")
            return 0
        username = args.username.strip().lower()
        if args.command == "create-admin":
            if username == config.LOCAL_ADMIN or not 3 <= len(username) <= 64:
                sys.exit("Choose a username of 3 to 64 characters (not 'local-admin').")
            if db.query(User).filter(User.username == username).first():
                sys.exit(f"'{username}' already exists. Use reset-password to change its password.")
            db.add(User(username=username, full_name=args.full_name, role="admin",
                        password_hash=auth.hash_password(ask_password())))
            db.commit()
            print(f"Administrator '{username}' created.")
            return 0
        user = db.query(User).filter(User.username == username).first()
        if not user or username == config.LOCAL_ADMIN:
            sys.exit(f"No account '{username}'.")
        user.password_hash = auth.hash_password(ask_password())
        auth.end_sessions(db, user.id)
        db.commit()
        print(f"Password changed for '{username}'. Their existing logins have ended.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
