"""Password hashing and role permissions.

Demo passwords live only in the seed module and the documentation. They are
not written to the audit log.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings

PERMISSIONS = {
    "administrator": {"read", "ingest", "reconcile", "investigate", "report", "approve", "migrate", "admin", "rules"},
    "finance_analyst": {"read", "ingest", "reconcile", "investigate", "report", "migrate"},
    "reviewer": {"read", "investigate", "approve", "report"},
    "auditor": {"read"},
}


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 600_000)
    return f"pbkdf2_sha256$600000${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds, salt, digest = stored.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    check = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        int(rounds),
    )
    return secrets.compare_digest(check.hex(), digest)


def create_access_token(user_id: str, email: str, roles: list[str]) -> str:
    settings = get_settings()
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
    payload = {"sub": user_id, "email": email, "roles": roles, "exp": expires}
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    return jwt.decode(token, settings.secret_key, algorithms=["HS256"])


def permissions_for(roles: list[str]) -> set[str]:
    granted: set[str] = set()
    for role in roles:
        granted |= PERMISSIONS.get(role, set())
    return granted
