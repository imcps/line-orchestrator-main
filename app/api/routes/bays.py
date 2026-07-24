"""Bay endpoints. Routes are thin: validation + delegation only."""

from typing import List

from fastapi import APIRouter, status

from app.api.dependencies import BayServiceDep
from app.schemas.bay import BayCreate, BayRead

router = APIRouter(prefix="/bays", tags=["bays"])


@router.post("", response_model=BayRead, status_code=status.HTTP_201_CREATED)
def create_bay(payload: BayCreate, service: BayServiceDep) -> BayRead:
    """Register a processing bay."""
    return BayRead.model_validate(service.register(payload))


@router.get("", response_model=List[BayRead])
def list_bays(service: BayServiceDep) -> List[BayRead]:
    """List all bays."""
    return [BayRead.model_validate(b) for b in service.list_all()]
