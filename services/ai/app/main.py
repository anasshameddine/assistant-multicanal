import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import broker
from app.consumer import start_consumer

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.stats = {"processed": 0, "rejected": 0, "last": None}
    app.state.connection = await broker.connect()
    channel = await app.state.connection.channel()
    exchange = await broker.declare_exchange(channel)
    await start_consumer(channel, exchange, app.state.stats)
    yield
    await app.state.connection.close()


app = FastAPI(title="AI service", version="0.4.0", lifespan=lifespan)


@app.get("/health")
@app.get("/api/v1/ai/health")
async def health() -> dict:
    broker_up = not app.state.connection.is_closed
    return {
        "status": "ok" if broker_up else "degraded",
        "service": "ai",
        "broker": "up" if broker_up else "down",
        "messages_processed": app.state.stats["processed"],
        "messages_rejected": app.state.stats["rejected"],
        "last_triage": app.state.stats["last"],
    }
