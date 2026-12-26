import html
import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import gmail_oauth
from app.crypto import encrypt_json
from app.db import get_session
from app.errors import ApiError
from app.models import ConnectedAccount
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1/channels/gmail", tags=["gmail"])


@router.post("/connect")
async def connect(user_id: uuid.UUID = Depends(get_current_user_id)) -> dict:
    return {"authorization_url": gmail_oauth.build_authorization_url(user_id)}


@router.get("/callback", response_class=HTMLResponse)
async def callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    session: AsyncSession = Depends(get_session),
) -> HTMLResponse:
    if error or not code or not state:
        raise ApiError(400, "oauth_denied", "Autorisation Google refusee ou incomplete")

    user_id = gmail_oauth.read_state(state)
    tokens = await gmail_oauth.exchange_code(code)

    refresh_token = tokens.get("refresh_token")
    access_token = tokens.get("access_token")
    if not refresh_token or not access_token:
        raise ApiError(400, "oauth_no_refresh_token", "Google n'a pas fourni de refresh token")

    email = await gmail_oauth.fetch_email(access_token)
    credentials = encrypt_json(
        {"refresh_token": refresh_token, "scope": tokens.get("scope", "")}
    )

    result = await session.execute(
        select(ConnectedAccount).where(
            ConnectedAccount.user_id == user_id,
            ConnectedAccount.channel == "gmail",
            ConnectedAccount.external_id == email,
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        session.add(
            ConnectedAccount(
                user_id=user_id,
                channel="gmail",
                external_id=email,
                label=email,
                credentials_encrypted=credentials,
            )
        )
    else:
        account.credentials_encrypted = credentials
        account.status = "active"
    await session.commit()

    page = (
        "<html><body style='font-family:sans-serif;text-align:center;margin-top:4rem'>"
        f"<h2>Compte Gmail connecte : {html.escape(email)}</h2>"
        "<p>Tu peux fermer cet onglet.</p></body></html>"
    )
    return HTMLResponse(page)
