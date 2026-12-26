import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Profile(Base):
    """Ce que l'assistant doit savoir sur le proprietaire de la boite."""

    __tablename__ = "profiles"
    __table_args__ = {"schema": "ai"}

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    # "general" sert de profil par defaut ; une plateforme peut avoir le sien.
    channel: Mapped[str] = mapped_column(String(20), primary_key=True, default="general")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
