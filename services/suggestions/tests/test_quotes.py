import asyncio
import uuid
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app import quotes
from app.db import Base
from app.errors import ApiError

USER_A, USER_B = uuid.uuid4(), uuid.uuid4()
TODAY = date(2026, 12, 26)


def line(price, quantity, label="Site vitrine"):
    return quotes.Line(label=label, price=Decimal(price), quantity=Decimal(quantity))


def test_totals_are_exact():
    amounts = quotes.totals([line("2500", "1"), line("300", "3")], Decimal("20"), Decimal("40"))
    assert amounts == {
        "net": Decimal("3400.00"), "vat": Decimal("680.00"),
        "total": Decimal("4080.00"), "deposit": Decimal("1632.00"),
    }


def test_numbers_follow_and_each_user_has_its_own_settings():
    async def main():
        engine = create_async_engine(
            "sqlite+aiosqlite://", poolclass=StaticPool,
            execution_options={"schema_translate_map": {"suggestions": None}},
        )
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await quotes.write_settings(quotes.Settings(name="Atelier Web"), USER_A, session)
            quote = quotes.QuoteIn(client_name="Société “Étoile” – نور", lines=[line("2500", "1")])
            first, content = await quotes.create_quote(session, USER_A, quote, TODAY)
            second, _ = await quotes.create_quote(session, USER_A, quote, TODAY)
            assert (first, second) == ("DEV-2026-0001", "DEV-2026-0002")
            assert content.startswith(b"%PDF")
            assert (await quotes.read_settings(USER_B, session)).name == ""
            with pytest.raises(ApiError):
                await quotes.create_quote(session, USER_B, quote, TODAY)
        await engine.dispose()

    asyncio.run(main())
