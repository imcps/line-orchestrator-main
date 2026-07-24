"""Pydantic schemas for bays (API contracts)."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import BayStatus


class BayCreate(BaseModel):
    """Payload to register a processing bay."""

    bay_name: str = Field(min_length=1, max_length=64, examples=["VAL_01"])
    station_name: str = Field(min_length=1, max_length=64, examples=["VAL"])


class BayRead(BaseModel):
    """Bay state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    bay_name: str
    station_name: str
    status: BayStatus
    occupied_vehicle_vin: Optional[str]
