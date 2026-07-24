"""Pydantic schemas for twin events (API contracts)."""

from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict


class EventRead(BaseModel):
    """One entry in the twin's append-only event log."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    entity_type: str
    entity_id: str
    event_type: str
    detail: Optional[Dict[str, Any]]
