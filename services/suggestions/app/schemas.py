import base64
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    external_id: str
    channel: str
    sender: str
    subject: str
    body: str
    attachments: list[str]
    category: str
    urgency: str
    needs_reply: bool
    suspicious: bool
    uncertain: bool
    proposed_reply: str | None
    model: str | None
    triage_version: str | None = None
    status: str
    final_text: str | None
    created_at: datetime
    decided_at: datetime | None
    sent_at: datetime | None
    reply_attachment: str | None
    corrected_category: str | None = None
    rating: int | None = None
    feedback_tags: list[str] | None = None
    feedback_comment: str | None = None


MAX_FILE_BYTES = 5 * 1024 * 1024

# Memes noms que le tri du service ai (verifie par les tests de contrat).
CATEGORIES = (
    "notification_auto", "demande_devis", "stage_pfe", "correction_cv", "rendu_travail",
    "rattrapage", "examen", "support_cours", "reclamation", "remerciement", "rendez_vous",
    "demande_info", "autre",
)


class CategoryIn(BaseModel):
    category: str

    @field_validator("category")
    @classmethod
    def known(cls, value: str) -> str:
        if value not in CATEGORIES:
            raise ValueError("categorie inconnue")
        return value


FEEDBACK_TAGS = ("too_long", "too_short", "tone", "invented", "off_topic", "language", "slow")


class FeedbackIn(BaseModel):
    """Note de 1 a 5 sur la reponse proposee par le LLM."""

    rating: int = Field(ge=1, le=5)
    tags: list[str] = Field(default_factory=list, max_length=len(FEEDBACK_TAGS))
    comment: str = Field(default="", max_length=500)

    @field_validator("tags")
    @classmethod
    def known_tags(cls, value: list[str]) -> list[str]:
        if any(tag not in FEEDBACK_TAGS for tag in value):
            raise ValueError("critere inconnu")
        return list(dict.fromkeys(value))


class AttachmentIn(BaseModel):
    """Fichier joint a la reponse : il part avec l'evenement, seul son nom est enregistre."""

    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=(MAX_FILE_BYTES + 2) // 3 * 4)

    @field_validator("name")
    @classmethod
    def safe_name(cls, value: str) -> str:
        value = " ".join(value.replace("\\", "/").split("/")[-1].split())
        if value in ("", ".", ".."):
            raise ValueError("nom de fichier invalide")
        return value

    @field_validator("content")
    @classmethod
    def valid_base64(cls, value: str) -> str:
        if len(base64.b64decode(value, validate=True)) > MAX_FILE_BYTES:
            raise ValueError("fichier trop gros")
        return value


class AcceptIn(BaseModel):
    attachment: AttachmentIn | None = None


class EditIn(AcceptIn):
    text: str = Field(min_length=1, max_length=5000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("texte vide")
        return value.strip()
