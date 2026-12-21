import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AccountOut(BaseModel):
    """Un compte connecte, SANS ses identifiants (jamais exposes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    channel: str
    label: str
    status: str
    created_at: datetime
