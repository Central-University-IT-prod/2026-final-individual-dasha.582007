from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from api.schemas.openapi import ApiErrorResponse
from api.schemas.users import UserLoginSchema, UserReturnSchema
from core.authorization import create_jwt_token, get_user_by_email, verify_password
from core.db_settings import get_db

router = APIRouter(prefix="/api/v1", tags=["Auth"])


@router.post(
    "/login",
    summary="Login",
    description=("Аутентификация пользователя и выдача JWT"),
    responses={
        401: {"description": "Неверный логин или пароль", "model": ApiErrorResponse},
        400: {"description": "Невалидный JSON", "model": ApiErrorResponse},
        423: {
            "description": "Доступ запрещён (например, пользователь деактивирован).",
            "model": ApiErrorResponse,
        },
    },
)
async def login(user_data: UserLoginSchema, response: Response, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_email(str(user_data.email), db)
    if user is None:
        raise HTTPException(status_code=401)

    if not user.isActive:
        raise HTTPException(status_code=423)

    if not verify_password(user_data.password, user.hashedPassword):
        raise HTTPException(status_code=401)

    jwt_token = create_jwt_token(user.id, user.role)

    response.headers["Authorization"] = f"Bearer {jwt_token}"

    user_out = UserReturnSchema.model_validate(user)

    return {"accessToken": jwt_token, "expiresIn": 3600, "user": user_out}
