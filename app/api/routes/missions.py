"""Mission endpoints. Routes are thin: validation + delegation only."""

from typing import List

from fastapi import APIRouter, status

from app.api.dependencies import MissionServiceDep
from app.schemas.mission import MissionCreate, MissionRead

router = APIRouter(prefix="/missions", tags=["missions"])


@router.post("", response_model=MissionRead, status_code=status.HTTP_201_CREATED)
def create_mission(payload: MissionCreate, service: MissionServiceDep) -> MissionRead:
    """Request an AV movement mission."""
    return MissionRead.model_validate(service.create(payload))


@router.get("", response_model=List[MissionRead])
def list_missions(service: MissionServiceDep) -> List[MissionRead]:
    """List all missions."""
    return [MissionRead.model_validate(m) for m in service.list_all()]


@router.get("/{mission_id}", response_model=MissionRead)
def get_mission(mission_id: str, service: MissionServiceDep) -> MissionRead:
    """Fetch one mission by its public id."""
    return MissionRead.model_validate(service.get(mission_id))
