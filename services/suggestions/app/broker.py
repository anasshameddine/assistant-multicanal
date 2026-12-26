import asyncio
import logging

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message

from app.config import settings
from app.events import Event

log = logging.getLogger("suggestions.broker")


async def connect(retries: int = 10, delay: float = 3.0):
    """Se connecte a RabbitMQ avec plusieurs tentatives (il peut demarrer apres nous)."""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return await aio_pika.connect_robust(settings.rabbitmq_url)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            log.warning("RabbitMQ indisponible (tentative %s/%s)", attempt, retries)
            await asyncio.sleep(delay)
    raise RuntimeError("Impossible de joindre RabbitMQ") from last_error


async def declare_exchange(channel):
    return await channel.declare_exchange(
        settings.events_exchange, ExchangeType.TOPIC, durable=True
    )


async def publish(exchange, routing_key: str, event: Event) -> None:
    await exchange.publish(
        Message(
            body=event.model_dump_json().encode(),
            content_type="application/json",
            message_id=str(event.id),
            correlation_id=event.correlation_id,
            delivery_mode=DeliveryMode.PERSISTENT,
        ),
        routing_key=routing_key,
    )
