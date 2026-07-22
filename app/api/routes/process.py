"""Process-completion endpoint (Milestone 2). Thin route, logic in service."""

from fastapi import APIRouter

from app.api.dependencies import OrchestrationServiceDep
from app.schemas.process import ProcessCompleteRequest, ProcessCompleteResponse

router = APIRouter(tags=["orchestration"])


@router.post("/process-complete", response_model=ProcessCompleteResponse)
def process_complete(
    payload: ProcessCompleteRequest, service: OrchestrationServiceDep
) -> ProcessCompleteResponse:
    """Report a finished process step; returns the routing decision."""
    result = service.process_complete(payload.vin, payload.station)
    return ProcessCompleteResponse(
        next_station=result.next_station,
        mission_created=result.mission_created,
        mission_id=result.mission_id,
        allocated_bay=result.allocated_bay,
        allocated_queue=result.allocated_queue,
    )
