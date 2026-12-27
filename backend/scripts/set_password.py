"""Set a user's password (prompted, so it never appears in your shell history).

docker compose exec api python -m scripts.set_password agent@example.com
"""

import getpass
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m scripts.set_password EMAIL")
    email = sys.argv[1].strip().lower()
    password = getpass.getpass("New password (8 to 72 characters): ")
    if not 8 <= len(password.encode("utf-8")) <= 72:
        sys.exit("The password must be 8 to 72 bytes long.")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords did not match.")
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            sys.exit(f"No user with email {email}")
        user.password_hash = hash_password(password)
        user.token_version += 1  # sign out existing sessions
        db.commit()
    print(f"Password updated for {email}")


if __name__ == "__main__":
    main()
