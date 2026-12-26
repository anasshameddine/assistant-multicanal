import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager, suppress

import aio_pika
import httpx
from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from app.bot import Bot
from app.config import settings
from app.errors import ApiError
from app.security import get_current_user_id
from app.store import Store

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
# httpx journalise les adresses : celle de Telegram contient le jeton du bot.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("notification")
router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


def telegram_api(client: httpx.AsyncClient):
    async def call(method: str, **params):
        response = await client.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/{method}",
            json=params,
            timeout=40,
        )
        data = response.json()
        if not data.get("ok"):
            # Code seulement : ni adresse (jeton), ni contenu.
            raise RuntimeError(f"telegram {method} code={data.get('error_code')}")
        return data["result"]

    return call


def suggestions_api(client: httpx.AsyncClient):
    async def call(path: str, token: str, body: dict) -> int:
        response = await client.post(
            settings.suggestions_url + path,
            json=body,
            headers={"Authorization": f"Bearer {token}"},
            timeout=15,
        )
        return response.status_code

    return call


async def listen(bot: Bot, state) -> None:
    """Interrogation longue : l'application locale n'a pas d'adresse publique pour un webhook."""
    offset = 0
    while True:
        try:
            if not state.username:
                state.username = (await bot.telegram("getMe"))["username"]
            for update in await bot.telegram("getUpdates", offset=offset, timeout=30):
                offset = update["update_id"] + 1
                try:
                    await bot.handle(update)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("mise a jour ignoree erreur=%s", type(exc).__name__)
        except Exception as exc:  # noqa: BLE001
            logger.warning("telegram injoignable erreur=%s", type(exc).__name__)
            await asyncio.sleep(10)


async def consume(bot: Bot):
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    channel = await connection.channel()
    await channel.set_qos(prefetch_count=5)
    exchange = await channel.declare_exchange(
        settings.events_exchange, aio_pika.ExchangeType.TOPIC, durable=True
    )
    queue = await channel.declare_queue("notification.proposal_created", durable=True)
    await queue.bind(exchange, routing_key="proposal.created")

    async def handle(message) -> None:
        async with message.process(requeue=False):
            event = json.loads(message.body)
            sent = await bot.notify(event)
            logger.info("proposition id=%s notifiee=%s", event.get("id"), sent)

    await queue.consume(handle)
    return connection


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.username = ""
    app.state.store = Store(settings.data_file)
    async with httpx.AsyncClient() as client:
        task = connection = None
        if settings.telegram_bot_token:
            bot = Bot(app.state.store, telegram_api(client), suggestions_api(client))
            connection = await consume(bot)
            task = asyncio.create_task(listen(bot, app.state))
        else:
            logger.info("TELEGRAM_BOT_TOKEN absent : notifications desactivees")
        yield
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if connection:
            await connection.close()


app = FastAPI(title="Notification service", version="0.1.0", lifespan=lifespan)


@router.get("/status")
async def status(request: Request, user_id: uuid.UUID = Depends(get_current_user_id)) -> dict:
    return {
        "configured": bool(request.app.state.username),
        "linked": request.app.state.store.chat_of(str(user_id)) is not None,
        "bot": request.app.state.username,
    }


@router.post("/link")
async def link(request: Request, user_id: uuid.UUID = Depends(get_current_user_id)) -> dict:
    username = request.app.state.username
    if not username:
        raise ApiError(503, "bot_not_configured", "Bot Telegram non configure")
    code = request.app.state.store.new_code(str(user_id))
    return {"url": f"https://t.me/{username}?start={code}"}


@router.delete("/link", status_code=204)
async def unlink(request: Request, user_id: uuid.UUID = Depends(get_current_user_id)) -> None:
    request.app.state.store.unlink(str(user_id))


app.include_router(router)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
        headers=exc.headers,
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "notification"}
