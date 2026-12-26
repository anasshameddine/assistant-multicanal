import asyncio
import json
import logging

from app import service
from app.db import SessionLocal

logger = logging.getLogger("suggestions.consumer")

QUEUES = {
    "suggestions.proposal_created": ("proposal.created", service.store_proposal),
    "suggestions.reply_sent": ("reply.sent", service.mark_sent),
    "suggestions.reply_failed": ("reply.failed", service.mark_failed),
}


def _handler(action):
    async def handle(message) -> None:
        try:
            event = json.loads(message.body)
        except ValueError:
            logger.warning("evenement illisible, ignore")
            await message.ack()
            return
        try:
            async with SessionLocal() as session:
                applied = await action(session, event)
        except Exception as exc:  # noqa: BLE001
            # Base indisponible : on remet en file apres une pause.
            logger.error("traitement impossible id=%s cause=%s", event.get("id"), type(exc).__name__)
            await asyncio.sleep(5)
            await message.nack(requeue=True)
            return
        logger.info("evenement %s id=%s applique=%s", event.get("type"), event.get("id"), applied)
        await message.ack()

    return handle


async def start_consumers(channel, exchange) -> None:
    await channel.set_qos(prefetch_count=10)
    for name, (routing_key, action) in QUEUES.items():
        queue = await channel.declare_queue(name, durable=True)
        await queue.bind(exchange, routing_key=routing_key)
        await queue.consume(_handler(action))
