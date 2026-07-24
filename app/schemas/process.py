"""Pydantic schemas for process-completion orchestration (API contracts)."""

from typing import Optional

from pydantic import BaseModel, Field


class ProcessCompleteRequest(BaseModel):
    """MES reports a vehicle finished a process step."""

    vin: str = Field(min_length=1, max_length=32, examples=["CAR001"])
    station: str = Field(min_length=1, max_length=64, examples=["RIGS"])


class ProcessCompleteResponse(BaseModel):
    """Routing decision for the vehicle."""

    next_station: Optional[str]
    mission_created: bool
    mission_id: Optional[str] = None
    allocated_bay: Optional[str] = None
    allocated_queue: Optional[str] = None
