from typing import ClassVar

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    admin_email: str
    admin_password: str
    admin_login: str

    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str

    redis_host: str
    redis_port: int

    random_secret: str
    algorithm: ClassVar[str] = "HS256"

    decision_salt: str

    @property
    def db_url(self) -> str:
        return f"DB_USER:REDACTED_PASSWORD@{self.db_host}:{self.db_port}/{self.db_name}"

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}"


settings = Settings()
