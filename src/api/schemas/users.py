from enum import Enum

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field


class Role(str, Enum):
    USER = "USER"
    ADMIN = "ADMIN"
    EXPERIMENTER = "EXPERIMENTER"
    APPROVER = "APPROVER"
    VIEWER = "VIEWER"


class Platform(str, Enum):
    ANDROID = "ANDROID"
    IOS = "IOS"
    WEB = "WEB"


class Subscription(str, Enum):
    BASIC = "BASIC"
    PREMIUM = "PREMIUM"


class UserCreateSchema(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    login: str = Field(..., max_length=100)
    password: str = Field(..., max_length=100)

    role: Role = Field(...)
    isActive: bool | None = Field(default=True)


class UserLoginSchema(BaseModel):
    email: EmailStr = Field(...)
    password: str = Field(...)


class UserReturnSchema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    login: str
    role: Role
    isActive: bool
    createdAt: AwareDatetime
    updatedAt: AwareDatetime


class UserPutAdminSchema(BaseModel):
    email: EmailStr = Field(..., max_length=254)
    login: str = Field(..., max_length=100)

    role: Role = Field(...)
    isActive: bool | None = Field(default=True)


class UserListSchema(BaseModel):
    items: list[UserReturnSchema]
    page: int
    size: int
    total: int
