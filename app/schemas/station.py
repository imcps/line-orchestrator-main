"""Pydantic schemas for stations (API contracts)."""

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import StationStatus


class StationCreate(BaseModel):
    """Payload to register a process station."""

    station_name: str = Field(min_length=1, max_length=64, examples=["VAL"])
    x_coordinate: float = 0.0
    y_coordinate: float = 0.0
    status: StationStatus = StationStatus.ACTIVE
    capacity: int = Field(default=1, ge=1)


class StationRead(BaseModel):
    """Station state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    station_name: str
    x_coordinate: float
    y_coordinate: float
    status: StationStatus
    capacity: int
