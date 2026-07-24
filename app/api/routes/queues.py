"""Queue endpoints. Routes are thin: validation + delegation only."""

from typing import List

from fastapi import APIRouter, status

from app.api.dependencies import QueueServiceDep
from app.schemas.queue import QueueCreate, QueueRead

router = APIRouter(prefix="/queues", tags=["queues"])


@router.post("", response_model=QueueRead, status_code=status.HTTP_201_CREATED)
def create_queue(payload: QueueCreate, service: QueueServiceDep) -> QueueRead:
    """Register a station queue."""
    return QueueRead.model_validate(service.register(payload))


@router.get("", response_model=List[QueueRead])
def list_queues(service: QueueServiceDep) -> List[QueueRead]:
    """List all queues."""
    return [QueueRead.model_validate(q) for q in service.list_all()]
