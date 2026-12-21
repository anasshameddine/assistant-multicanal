"""Test d'aller-retour : publie un evenement et le relit via une file temporaire.

Lancer : docker compose exec channels python -m app.publish_test
"""
import asyncio
import json

from app import broker
from app.events import Event


async def main() -> None:
    connection = await broker.connect(retries=3)
    async with connection:
        channel = await connection.channel()
        exchange = await broker.declare_exchange(channel)
        queue = await channel.declare_queue(exclusive=True, auto_delete=True)
        await queue.bind(exchange, routing_key="message.received")

        event = Event(type="message.received", payload={"test": True})
        await broker.publish(exchange, "message.received", event)

        incoming = await queue.get(timeout=5)
        await incoming.ack()
        data = json.loads(incoming.body)
        print("Evenement recu :", data["type"], data["id"])
        print("Aller-retour OK" if data["id"] == str(event.id) else "ID different !")


asyncio.run(main())
