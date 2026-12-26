import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import broker
from app.consumer import start_consumers
from app.errors import ApiError
from app.quotes import router as quotes_router
from app.routes import router

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.connection = await broker.connect()
    channel = await app.state.connection.channel()
    app.state.exchange = await broker.declare_exchange(channel)
    await start_consumers(channel, app.state.exchange)
    yield
    await app.state.connection.close()


app = FastAPI(title="Suggestions service", version="0.1.0", lifespan=lifespan)
app.include_router(router)
app.include_router(quotes_router)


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
@app.get("/api/v1/suggestions/health")
async def health() -> dict:
    broker_up = not app.state.connection.is_closed
    return {
        "status": "ok" if broker_up else "degraded",
        "service": "suggestions",
        "broker": "up" if broker_up else "down",
    }
