"""API tests use an isolated in-memory database."""

import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["SEED_ON_STARTUP"] = "false"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["DEMO_AS_OF"] = "2026-04-15"

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, engine
from app.models import Base
from app.services.seed_service import seed_database


@pytest.fixture(scope="session")
def client():
    Base.metadata.create_all(engine)
    session = SessionLocal()
    seed_database(session, payment_count=30)
    session.close()
    with TestClient(app()) as test_client:
        yield test_client


def app():
    from app.main import app as fastapi_app

    return fastapi_app
