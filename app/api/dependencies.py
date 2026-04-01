from fastapi import Header, HTTPException, status

from app.core.security import decode_access_token
from app.models.schemas import AuthenticatedUser


def get_current_user_from_header(authorization: str = Header(...)) -> AuthenticatedUser:
    try:
        scheme, token = authorization.split(" ", 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authorization header.",
        ) from exc

    if scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unsupported authentication scheme.",
        )

    return decode_access_token(token)

