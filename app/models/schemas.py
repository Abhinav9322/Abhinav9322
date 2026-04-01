from datetime import datetime

from pydantic import BaseModel, Field


class AuthenticatedUser(BaseModel):
    user_id: str
    username: str
    tenant_id: str = "default"


class TokenPayload(BaseModel):
    sub: str
    username: str
    tenant_id: str = "default"
    exp: datetime


class LoginRequest(BaseModel):
    username: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: AuthenticatedUser


class Citation(BaseModel):
    source: str
    location: str
    chunk_id: int | None = None


class ReindexResponse(BaseModel):
    task_id: str
    message: str


class QuestionMessage(BaseModel):
    type: str = Field(default="question")
    question: str

