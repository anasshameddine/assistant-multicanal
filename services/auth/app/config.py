from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    db_host: str = "postgres"
    db_port: int = 5432
    postgres_db: str = "assistant"
    auth_db_password: str

    jwt_secret: str = Field(min_length=32)
    jwt_expire_minutes: int = 30
    max_failed_attempts: int = 5
    lock_minutes: int = 15

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://auth_svc:{self.auth_db_password}"
            f"@{self.db_host}:{self.db_port}/{self.postgres_db}"
        )


settings = Settings()
