"""Create the first admin on a new server, where the demo accounts must not be used.

    docker compose exec api python -m scripts.create_admin you@yourdomain.com "Your Name"

The password is prompted, so it never appears in your shell history.
"""

import getpass
import sys

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit('Usage: python -m scripts.create_admin EMAIL "NAME"')
    email, name = sys.argv[1].strip().lower(), sys.argv[2].strip()
    if "@" not in email or not name:
        sys.exit("Give a real email address and a name.")
    password = getpass.getpass("Password (12 to 72 characters): ")
    if not 12 <= len(password) or len(password.encode("utf-8")) > 72:
        sys.exit("The password must be 12 to 72 characters long.")
    if password != getpass.getpass("Repeat it: "):
        sys.exit("The passwords did not match.")
    with SessionLocal() as db:
        if db.scalar(select(User).where(User.email == email)):
            sys.exit(f"{email} already exists")
        db.add(User(name=name, email=email, password_hash=hash_password(password), role="admin"))
        db.commit()
    print(f"Admin {email} created")


if __name__ == "__main__":
    main()
