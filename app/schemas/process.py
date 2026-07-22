"""Pydantic schemas for process-completion orchestration (API contracts)."""

from pydantic import BaseModel, Field


class ProcessCompleteRequest(BaseModel):
    """MES reports a vehicle finished a process step."""

    vin: str = Field(min_length=1, max_length=32, examples=["CAR001"])
    station: str = Field(min_length=1, max_length=64, examples=["RIGS"])


class ProcessCompleteResponse(BaseModel):
    """Routing decision for the vehicle."""

    next_station: str | None
    mission_created: bool
    mission_id: str | None = None
    allocated_bay: str | None = None
    allocated_queue: str | None = None
