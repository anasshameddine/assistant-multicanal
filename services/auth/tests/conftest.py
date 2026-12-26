import os
import uuid

# Les tests creent des adresses aleatoires : pas de liste d'autorisation ici.
os.environ["GOOGLE_ALLOWED_EMAILS"] = ""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.db import SessionLocal, engine
from app.main import app
from app.models import User


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    # Nettoyage : on supprime les utilisateurs crees par les tests
    async with SessionLocal() as session:
        await session.execute(delete(User).where(User.email.like("pytest-%")))
        await session.commit()
    await engine.dispose()


@pytest.fixture
def email() -> str:
    return f"pytest-{uuid.uuid4().hex[:12]}@example.com"


GOOD_PASSWORD = "MotDePasse-Solide-123"
