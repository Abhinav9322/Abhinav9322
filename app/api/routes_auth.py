from fastapi import APIRouter, HTTPException, status

from app.core.security import create_access_token
from app.models.schemas import LoginRequest, TokenResponse
from app.services.user_service import get_user_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest) -> TokenResponse:
    user = get_user_service().authenticate(payload.username, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    access_token = create_access_token(user)
    return TokenResponse(access_token=access_token, user=user)

