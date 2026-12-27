import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


class Proposal(Base):
    """Un message recu, la reponse proposee et la decision de l'utilisateur."""

    __tablename__ = "proposals"
    __table_args__ = (
        UniqueConstraint("account_id", "external_id", name="uq_proposal_message"),
        {"schema": "suggestions"},
    )

    # Identifiant de l'evenement proposal.created : un doublon est rejete par la cle.
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False, index=True)
    account_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    thread_id: Mapped[str | None] = mapped_column(String(128))
    message_id_header: Mapped[str | None] = mapped_column(Text)
    sender: Mapped[str] = mapped_column(Text, nullable=False, default="")
    subject: Mapped[str] = mapped_column(Text, nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Noms seulement : le contenu des fichiers n'est jamais telecharge ni stocke.
    attachments: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    urgency: Mapped[str] = mapped_column(String(10), nullable=False)
    needs_reply: Mapped[bool] = mapped_column(Boolean, nullable=False)
    suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False)
    uncertain: Mapped[bool] = mapped_column(Boolean, nullable=False)
    proposed_reply: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(100))
    # Version du tri (regles ou modele vN) au moment du classement.
    triage_version: Mapped[str | None] = mapped_column(String(20))
    prompt_version: Mapped[str | None] = mapped_column(String(16))
    # Note de l'utilisateur sur la reponse proposee (une seule, modifiable).
    rating: Mapped[int | None] = mapped_column(Integer)
    feedback_tags: Mapped[list[str] | None] = mapped_column(JSON)
    feedback_comment: Mapped[str | None] = mapped_column(String(500))
    rated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Categorie corrigee par l'utilisateur : sert au reentrainement.
    corrected_category: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(12), nullable=False, index=True)
    final_text: Mapped[str | None] = mapped_column(Text)
    reply_attachment: Mapped[str | None] = mapped_column(String(200))
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class QuoteSettings(Base):
    """Informations et grille tarifaire d'un utilisateur, et dernier numero de devis."""

    __tablename__ = "quote_settings"
    __table_args__ = {"schema": "suggestions"}

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
