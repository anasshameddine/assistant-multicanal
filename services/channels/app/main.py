import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import broker, poller, sender, telegram_poller
from app.errors import ApiError
from app.routes import router
from app.routes_attachments import router as attachments_router
from app.routes_gmail import router as gmail_router
from app.routes_telegram import router as telegram_router

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.connection = await broker.connect()
    channel = await app.state.connection.channel()
    app.state.exchange = await broker.declare_exchange(channel)
    await sender.start_consumer(channel, app.state.exchange)
    task = asyncio.create_task(poller.run(app.state.exchange))
    telegram_task = asyncio.create_task(telegram_poller.run(app.state.exchange))
    yield
    task.cancel()
    telegram_task.cancel()
    await app.state.connection.close()


app = FastAPI(title="Channels service", version="0.5.0", lifespan=lifespan)
app.include_router(router)
app.include_router(gmail_router)
app.include_router(attachments_router)
app.include_router(telegram_router)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=400,
        content={"error": {"code": "validation_error", "message": "Donnees invalides"}},
    )


@app.get("/health")
@app.get("/api/v1/channels/health")
async def health() -> dict:
    broker_up = not app.state.connection.is_closed
    return {
        "status": "ok" if broker_up else "degraded",
        "service": "channels",
        "broker": "up" if broker_up else "down",
    }
