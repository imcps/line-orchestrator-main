"""Pydantic schemas for missions (API contracts)."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import MissionStatus


class MissionCreate(BaseModel):
    """Payload to request an AV movement mission."""

    vehicle_vin: str = Field(min_length=1, max_length=32, examples=["CAR001"])
    source: str = Field(min_length=1, max_length=64, examples=["RIGS"])
    destination: str = Field(min_length=1, max_length=64, examples=["VAL"])


class MissionRead(BaseModel):
    """Mission state."""

    model_config = ConfigDict(from_attributes=True)

    mission_id: str
    vehicle_vin: str
    source: str
    destination: str
    status: MissionStatus
    created_at: datetime
    completed_at: Optional[datetime]
