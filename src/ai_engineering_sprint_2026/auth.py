import secrets
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import get_settings

bearer = HTTPBearer(auto_error=False)


@dataclass
class User:
    name: str
    role: str


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> User:
    if credentials:
        for entry in get_settings().auth_tokens.split(","):
            parts = entry.strip().split(":")
            if len(parts) == 3 and secrets.compare_digest(
                parts[0].encode(), credentials.credentials.encode()
            ):
                return User(name=parts[1], role=parts[2])
    raise HTTPException(status_code=401, detail="Missing or invalid token")


def require_role(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Your role cannot do this")
        return user

    return check