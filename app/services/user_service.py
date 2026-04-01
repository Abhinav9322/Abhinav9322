from functools import lru_cache

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.models.schemas import AuthenticatedUser


class UserService:
    def __init__(self) -> None:
        settings = get_settings()
        self._users: dict[str, dict[str, str]] = {}
        for user in settings.seed_users:
            self._users[user.username] = {
                "user_id": user.user_id,
                "tenant_id": user.tenant_id,
                "username": user.username,
                "hashed_password": hash_password(user.password),
            }

    def authenticate(self, username: str, password: str) -> AuthenticatedUser | None:
        user = self._users.get(username)
        if not user:
            return None
        if not verify_password(password, user["hashed_password"]):
            return None
        return AuthenticatedUser(
            user_id=user["user_id"],
            username=user["username"],
            tenant_id=user["tenant_id"],
        )


@lru_cache
def get_user_service() -> UserService:
    return UserService()

