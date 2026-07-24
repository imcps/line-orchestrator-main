"""Twin event log endpoints. Thin route, logic in service."""

from typing import List, Optional

from fastapi import APIRouter, Query

from app.api.dependencies import EventServiceDep
from app.schemas.event import EventRead

router = APIRouter(prefix="/events", tags=["digital-twin"])


@router.get("", response_model=List[EventRead])
def list_events(
    service: EventServiceDep,
    entity_id: Optional[str] = Query(
        default=None, description="Filter by VIN or mission id"
    ),
    limit: int = Query(default=100, ge=1, le=1000),
) -> List[EventRead]:
    """Newest-first twin event history."""
    return [
        EventRead.model_validate(e)
        for e in service.history(entity_id=entity_id, limit=limit)
    ]
