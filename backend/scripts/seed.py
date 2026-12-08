from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User

DEMO_PASSWORD = "ChangeMe123!"  # development only, never reuse in production

DEMO_USERS = [
    ("Admin User", "admin@example.com", "admin"),
    ("Agent Alex", "agent@example.com", "agent"),
    ("Regular User", "user@example.com", "user"),
]


def main() -> None:
    with SessionLocal() as db:
        for name, email, role in DEMO_USERS:
            if db.scalar(select(User).where(User.email == email)):
                continue  # already seeded, so running this twice is safe
            db.add(
                User(
                    name=name,
                    email=email,
                    password_hash=hash_password(DEMO_PASSWORD),
                    role=role,
                )
            )
        db.commit()
    print("Seed complete")


if __name__ == "__main__":
    main()
