"""Database session and the money column type.

PostgreSQL stores amounts as NUMERIC so SQL aggregates in the warehouse stay
exact. SQLite tests store the same values as text. Both paths return Decimal
to application code.
"""

from collections.abc import Generator
from decimal import Decimal

from sqlalchemy import Numeric, String, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from app.config import get_settings


class Base(DeclarativeBase):
    pass


class MoneyAmount(TypeDecorator):
    """Exact decimal money.

    Four decimal places are retained so fee intermediates can be audited.
    Currency display scale is applied later by the money module.
    """

    impl = Numeric(20, 4)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "sqlite":
            return dialect.type_descriptor(String(40))
        return dialect.type_descriptor(Numeric(20, 4))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        quantized = Decimal(str(value)).quantize(Decimal("0.0001"))
        if dialect.name == "sqlite":
            return format(quantized, "f")
        return quantized

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Decimal(str(value)).quantize(Decimal("0.0001"))


class RateAmount(TypeDecorator):
    impl = Numeric(18, 8)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "sqlite":
            return dialect.type_descriptor(String(40))
        return dialect.type_descriptor(Numeric(18, 8))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        quantized = Decimal(str(value)).quantize(Decimal("0.00000001"))
        if dialect.name == "sqlite":
            return format(quantized, "f")
        return quantized

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return Decimal(str(value))


def _engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    pool_kwargs = {"poolclass": StaticPool} if url.startswith("sqlite") and ":memory:" in url else {}
    engine = create_engine(url, future=True, pool_pre_ping=not url.startswith("sqlite"), connect_args=connect_args, **pool_kwargs)

    @event.listens_for(engine, "connect")
    def _sqlite_fk(dbapi_connection, _connection_record):
        if url.startswith("sqlite"):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


settings = get_settings()
engine = _engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_session() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
