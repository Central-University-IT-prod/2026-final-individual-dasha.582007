import datetime

from bcrypt import checkpw, gensalt, hashpw
from fastapi import HTTPException
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.schemas import JWTResult
from core.settings import settings
from models.models import UserModel


def create_jwt_token(user_id: int, role: str):
    now = datetime.datetime.utcnow()
    iat = int(now.timestamp())
    exp = int((now + datetime.timedelta(hours=1)).timestamp())
    payload = {"sub": str(user_id), "role": role, "iat": iat, "exp": exp}
    return jwt.encode(payload, settings.random_secret, algorithm=settings.algorithm)


def decode_jwt_token(token) -> JWTResult:
    credentials_exception = HTTPException(status_code=401)
    try:
        payload = jwt.decode(token, settings.random_secret, algorithms=[settings.algorithm])

        sub = payload.get("sub")
        if sub is None:
            raise credentials_exception
        user_id = sub

        role = payload.get("role")
        if role is None:
            raise credentials_exception

        if role not in ("ADMIN", "USER", "EXPERIMENTER", "APPROVER", "VIEWER"):
            raise credentials_exception
        user_role = role

    except (JWTError, ValueError):
        raise credentials_exception
    return JWTResult(id=int(user_id), role=user_role)


async def get_user_by_email(email: str, db: AsyncSession) -> UserModel | None:
    query = select(UserModel).where(UserModel.email == email)
    res = await db.execute(query)
    return res.scalar_one_or_none()


async def get_user_by_id(user_id: int, db: AsyncSession) -> UserModel | None:
    query = select(UserModel).where(UserModel.id == user_id)
    res = await db.execute(query)
    return res.scalar_one_or_none()


def hash_password(raw: str) -> str:
    return hashpw(raw.encode(), gensalt(rounds=12)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return checkpw(
        password.encode("utf-8"),
        password_hash.encode("utf-8"),
    )
