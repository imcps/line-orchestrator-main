"""Pydantic schemas for queues (API contracts)."""

from pydantic import BaseModel, ConfigDict, Field


class QueueCreate(BaseModel):
    """Payload to register a station queue (one per station, v1)."""

    queue_name: str = Field(min_length=1, max_length=64, examples=["Q1"])
    station_name: str = Field(min_length=1, max_length=64, examples=["VAL"])
    capacity: int = Field(default=1, ge=1)


class QueueRead(BaseModel):
    """Queue state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    queue_name: str
    station_name: str
    capacity: int
    current_count: int
