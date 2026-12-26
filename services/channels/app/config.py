from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_default_user: str
    rabbitmq_default_pass: str
    events_exchange: str = "assistant.events"

    db_host: str = "postgres"
    db_port: int = 5432
    postgres_db: str = "assistant"
    channels_db_password: str

    jwt_secret: str = Field(min_length=32)
    token_encryption_key: str

    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str = "http://127.0.0.1:8000/api/v1/channels/gmail/callback"

    gmail_poll_seconds: int = 60

    # Texte : une valeur vide ou fausse desactive Telegram sans bloquer le service.
    telegram_api_id: str = ""
    telegram_api_hash: str = ""
    telegram_poll_seconds: int = 20

    @property
    def rabbitmq_url(self) -> str:
        return (
            f"amqp://{self.rabbitmq_default_user}:{self.rabbitmq_default_pass}"
            f"@{self.rabbitmq_host}:{self.rabbitmq_port}/"
        )

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://channels_svc:{self.channels_db_password}"
            f"@{self.db_host}:{self.db_port}/{self.postgres_db}"
        )


settings = Settings()
