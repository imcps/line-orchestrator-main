"""Station endpoints. Routes are thin: validation + delegation only."""

from typing import List

from fastapi import APIRouter, status

from app.api.dependencies import StationServiceDep
from app.schemas.station import StationCreate, StationRead

router = APIRouter(prefix="/stations", tags=["stations"])


@router.post("", response_model=StationRead, status_code=status.HTTP_201_CREATED)
def create_station(payload: StationCreate, service: StationServiceDep) -> StationRead:
    """Register a process station."""
    return StationRead.model_validate(service.register(payload))


@router.get("", response_model=List[StationRead])
def list_stations(service: StationServiceDep) -> List[StationRead]:
    """List all stations."""
    return [StationRead.model_validate(s) for s in service.list_all()]
