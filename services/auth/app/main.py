from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors import ApiError
from app.google import router as google_router
from app.routes import router

app = FastAPI(title="Auth service", version="0.2.0")
app.include_router(router)
app.include_router(google_router)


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
    # On ne renvoie jamais les valeurs saisies (elles peuvent contenir un mot de passe).
    return JSONResponse(
        status_code=400,
        content={"error": {"code": "validation_error", "message": "Donnees invalides"}},
    )


@app.get("/health")
@app.get("/api/v1/auth/health")
def health() -> dict:
    return {"status": "ok", "service": "auth"}
