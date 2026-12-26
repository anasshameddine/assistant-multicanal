import asyncio
import json
import sys
import uuid
from datetime import datetime, timezone

import aio_pika

from app import broker
from app.consumer import ROUTING_KEY

# Usage : python -m app.send_sample [expediteur] [objet] [corps]
DEFAULTS = (
    "client@example.com",
    "Supports du cours",
    "Bonjour Monsieur, pouvez-vous nous envoyer les supports du cours ?",
)


async def main() -> None:
    sender, subject, body = (sys.argv[1:4] + list(DEFAULTS[len(sys.argv[1:4]):]))[:3]
    connection = await broker.connect()
    channel = await connection.channel()
    exchange = await broker.declare_exchange(channel)
    event = {
        "id": str(uuid.uuid4()),
        "type": ROUTING_KEY,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": str(uuid.uuid4()),
        "payload": {
            "channel": "gmail",
            "sender": sender,
            "subject": subject,
            "body": body,
        },
    }
    await exchange.publish(
        aio_pika.Message(
            body=json.dumps(event).encode(),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        ),
        routing_key=ROUTING_KEY,
    )
    print("Evenement publie :", event["id"])
    await connection.close()


asyncio.run(main())
