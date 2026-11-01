"""Request dependencies."""

import uuid

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_session
from app.models.identity import User
from app.services.auth_service import decode_access_token, permissions_for

bearer = HTTPBearer(auto_error=False)


def get_db(session: Session = Depends(get_session)) -> Session:
    return session


def request_id(request: Request) -> str:
    current = getattr(request.state, "request_id", None)
    if current:
        return current
    current = str(uuid.uuid4())
    request.state.request_id = current
    return current


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Sign in is required"})
    try:
        payload = decode_access_token(credentials.credentials)
    except Exception as exc:
        raise HTTPException(status_code=401, detail={"code": "invalid_token", "message": "Sign in again"}) from exc
    user = session.get(User, payload.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail={"code": "invalid_token", "message": "Sign in again"})
    return user


def require(permission: str):
    def dependency(user: User = Depends(get_current_user), session: Session = Depends(get_db)) -> User:
        codes = [link.role.code for link in user.role_links]
        if permission not in permissions_for(codes):
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "This action is outside your role"})
        return user

    return dependency
