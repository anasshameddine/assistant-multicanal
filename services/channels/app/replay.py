"""Outil de developpement : oublie les messages deja publies pour les relire."""

import asyncio

from sqlalchemy import delete

from app.db import SessionLocal
from app.models import ProcessedMessage


async def main() -> None:
    async with SessionLocal() as session:
        result = await session.execute(delete(ProcessedMessage))
        await session.commit()
    print(f"{result.rowcount} message(s) seront relus au prochain cycle.")


asyncio.run(main())
