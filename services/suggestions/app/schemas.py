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
    status: str
    final_text: str | None
    created_at: datetime
    decided_at: datetime | None
    sent_at: datetime | None


class EditIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)

    @field_validator("text")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("texte vide")
        return value.strip()
