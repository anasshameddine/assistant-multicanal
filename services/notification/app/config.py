from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    rabbitmq_host: str = "rabbitmq"
    rabbitmq_port: int = 5672
    rabbitmq_default_user: str
    rabbitmq_default_pass: str
    events_exchange: str = "assistant.events"

    jwt_secret: str = Field(min_length=32)
    # Vide : les notifications sont simplement desactivees.
    telegram_bot_token: str = ""
    suggestions_url: str = "http://suggestions:8000/api/v1"
    data_file: str = "/data/notification.sqlite"

    @property
    def rabbitmq_url(self) -> str:
        return (
            f"amqp://{self.rabbitmq_default_user}:{self.rabbitmq_default_pass}"
            f"@{self.rabbitmq_host}:{self.rabbitmq_port}/"
        )


settings = Settings()
