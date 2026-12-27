import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse

from app import broker
from app.consumer import start_consumer
from app.errors import ApiError
from app.ignore import router as ignore_router
from app.profile import router as profile_router
from app.quote_lines import router as quote_router
from app.reply_rules import router as rules_router

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.stats = {"processed": 0, "rejected": 0, "generated": 0, "generation_failed": 0}
    app.state.connection = await broker.connect()
    channel = await app.state.connection.channel()
    exchange = await broker.declare_exchange(channel)
    await start_consumer(channel, exchange, app.state.stats)
    yield
    await app.state.connection.close()


app = FastAPI(title="AI service", version="0.5.0", lifespan=lifespan)
app.include_router(profile_router)
app.include_router(quote_router)
app.include_router(ignore_router)
app.include_router(rules_router)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message}},
        headers=exc.headers,
    )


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
    }


@app.get("/metrics", response_class=PlainTextResponse)
async def metrics() -> str:
    """Compteurs pour Prometheus, sur le reseau interne seulement (la passerelle ne l'expose pas)."""
    lines = ["# TYPE assistant_ai_messages_total counter"]
    for result, value in sorted(app.state.stats.items()):
        lines.append(f'assistant_ai_messages_total{{result="{result}"}} {value}')
    return "\n".join(lines) + "\n"
