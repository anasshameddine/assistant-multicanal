import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Text, Uuid, func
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


class ReplyRules(Base):
    """Criteres de note souvent coches, par plateforme."""

    __tablename__ = "reply_rules"
    __table_args__ = {"schema": "ai"}

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    channel: Mapped[str] = mapped_column(String(20), primary_key=True)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)


class IgnoreList(Base):
    """Contacts et categories pour lesquels aucune reponse n'est preparee."""

    __tablename__ = "ignore_lists"
    __table_args__ = {"schema": "ai"}

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
