"""Pydantic schemas for vehicles (API contracts)."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import VehicleStatus


class VehicleCreate(BaseModel):
    """Payload to register a vehicle with the Digital Twin."""

    vin: str = Field(min_length=1, max_length=32, examples=["CAR001"])
    current_location: Optional[str] = Field(default=None, examples=["FA3"])
    status: VehicleStatus = VehicleStatus.WAITING
    x_coordinate: float = 0.0
    y_coordinate: float = 0.0


class VehicleRead(BaseModel):
    """Vehicle state as tracked by the Digital Twin."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    vin: str
    current_location: Optional[str]
    destination: Optional[str]
    status: VehicleStatus
    x_coordinate: float
    y_coordinate: float
    speed: float
    heading: float
    mission_id: Optional[str]
    queued_at: Optional[datetime]
    version: int
