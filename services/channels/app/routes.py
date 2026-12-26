import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import telegram
from app.db import get_session
from app.errors import ApiError
from app.models import ConnectedAccount
from app.schemas import AccountOut
from app.security import get_current_user_id

router = APIRouter(prefix="/api/v1/channels", tags=["channels"])


@router.get("/accounts", response_model=list[AccountOut])
async def list_accounts(
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> list[ConnectedAccount]:
    result = await session.execute(
        select(ConnectedAccount)
        .where(ConnectedAccount.user_id == user_id)
        .order_by(ConnectedAccount.created_at)
    )
    return list(result.scalars().all())


@router.delete("/accounts/{account_id}", status_code=204)
async def delete_account(
    account_id: uuid.UUID,
    user_id: uuid.UUID = Depends(get_current_user_id),
    session: AsyncSession = Depends(get_session),
) -> Response:
    account = await session.get(ConnectedAccount, account_id)
    if account and account.user_id == user_id and account.channel == "telegram":
        await telegram.forget(account)
    # Le filtre sur user_id garantit qu'on ne supprime jamais le compte d'un autre.
    result = await session.execute(
        delete(ConnectedAccount).where(
            ConnectedAccount.id == account_id, ConnectedAccount.user_id == user_id
        )
    )
    if result.rowcount == 0:
        raise ApiError(404, "not_found", "Compte introuvable")
    await session.commit()
    return Response(status_code=204)
