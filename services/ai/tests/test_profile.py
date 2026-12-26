import asyncio
import uuid

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import profile
from app.models import Profile


def test_platform_profile_falls_back_to_general(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite://").execution_options(
            schema_translate_map={"ai": None}
        )
        async with engine.begin() as connection:
            await connection.run_sync(Profile.__table__.create)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        monkeypatch.setattr(profile, "SessionLocal", maker)
        user = uuid.uuid4()
        async with maker() as session:
            session.add(Profile(user_id=user, channel="general", content="general"))
            session.add(Profile(user_id=user, channel="telegram", content="court"))
            await session.commit()
        assert await profile.load_profile(str(user), "telegram") == "court"
        assert await profile.load_profile(str(user), "gmail") == "general"
        assert await profile.load_profile(str(uuid.uuid4()), "gmail") == ""
        await engine.dispose()

    asyncio.run(scenario())
