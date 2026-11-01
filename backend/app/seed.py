"""Seed the configured database."""

from app.database import SessionLocal, engine
from app.models import Base
from app.services.seed_service import seed_database


def main() -> None:
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        organisation = seed_database(session)
        print(f"Seed ready for {organisation.name} ({organisation.id})")
    finally:
        session.close()


if __name__ == "__main__":
    main()
