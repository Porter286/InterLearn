"""Configure credentials for an existing seeded demo account."""

from argparse import ArgumentParser
from getpass import getpass
from secrets import token_urlsafe

from sqlalchemy import select

from app.auth import hash_password
from app.db import SessionLocal
from app.models import User
from app.seed import PEOPLE


def main() -> None:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("email", choices=[person[0] for person in PEOPLE])
    parser.add_argument("--generate", action="store_true", help="Print a new random password after saving it.")
    args = parser.parse_args()
    password = token_urlsafe(24) if args.generate else getpass("New demo password: ")
    if not args.generate and password != getpass("Repeat demo password: "):
        parser.error("Passwords did not match.")
    if not 12 <= len(password) <= 256:
        parser.error("Use 12 to 256 characters.")
    with SessionLocal.begin() as db:
        user = db.scalar(select(User).where(User.email == args.email).with_for_update())
        if user is None:
            parser.error("Run the demo seed before configuring passwords.")
        user.demo_password_hash = hash_password(password)
    print(password if args.generate else "Demo password saved.")


if __name__ == "__main__":
    main()
