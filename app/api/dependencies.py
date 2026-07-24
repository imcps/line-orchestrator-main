"""Dependency injection wiring for the API layer (composition root)."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

# Annotated is Python 3.9+; typing_extensions backports it identically for
# 3.8 and re-exports the stdlib version on newer Pythons (Python 3.8 target).
from typing_extensions import Annotated

from app.db.session import get_db
from app.integrations.avm import AvmClient, SimulatedAvmClient
from app.integrations.mes import MesClient, MockMesClient
from app.integrations.messaging import InMemoryEventPublisher
from app.repositories.bays import BayRepository
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.services.allocation_service import AllocationService
from app.services.bay_service import BayService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.movement_service import MovementService
from app.services.orchestration_service import OrchestrationService
from app.services.queue_service import QueueService
from app.services.station_service import StationService
from app.services.vehicle_service import VehicleService

DbSession = Annotated[Session, Depends(get_db)]


def get_avm_client(request: Request) -> AvmClient:
    """Milestone 5: the simulated AVM, wired to the app's single shared
    mock-SQS command queue (app.state.command_queue). Swap point for the
    real AVM client later — same Protocol, same call sites."""
    return SimulatedAvmClient(request.app.state.command_queue)


def get_mes_client() -> MesClient:
    """Swap point for the real MES adapter at Milestone 6."""
    return MockMesClient()


def get_event_service(db: DbSession) -> TwinEventService:
    return TwinEventService(EventRepository(db), InMemoryEventPublisher())


def get_vehicle_service(db: DbSession) -> VehicleService:
    return VehicleService(VehicleRepository(db), get_event_service(db))


def get_station_service(db: DbSession) -> StationService:
    return StationService(StationRepository(db))


def get_bay_service(db: DbSession) -> BayService:
    return BayService(BayRepository(db), StationRepository(db))


def get_queue_service(db: DbSession) -> QueueService:
    return QueueService(QueueRepository(db), StationRepository(db))


def get_mission_service(db: DbSession, request: Request) -> MissionService:
    return MissionService(
        MissionRepository(db),
        VehicleRepository(db),
        StationRepository(db),
        get_avm_client(request),
        get_event_service(db),
        BayRepository(db),
        QueueRepository(db),
    )


def get_allocation_service(db: DbSession, request: Request) -> AllocationService:
    return AllocationService(
        BayRepository(db),
        QueueRepository(db),
        VehicleRepository(db),
        get_mission_service(db, request),
        get_event_service(db),
    )


def get_orchestration_service(db: DbSession, request: Request) -> OrchestrationService:
    return OrchestrationService(
        VehicleRepository(db),
        StationRepository(db),
        get_mission_service(db, request),
        get_mes_client(),
        get_event_service(db),
        get_allocation_service(db, request),
    )


def get_movement_service(db: DbSession, request: Request) -> MovementService:
    """Constructed identically here and in MovementSimulator, so both paths
    apply the exact same business logic — the only difference is which
    Session (request-scoped vs. the simulator's own) backs the repos."""
    return MovementService(
        VehicleRepository(db),
        MissionRepository(db),
        BayRepository(db),
        QueueRepository(db),
        get_allocation_service(db, request),
        get_event_service(db),
    )


VehicleServiceDep = Annotated[VehicleService, Depends(get_vehicle_service)]
StationServiceDep = Annotated[StationService, Depends(get_station_service)]
BayServiceDep = Annotated[BayService, Depends(get_bay_service)]
QueueServiceDep = Annotated[QueueService, Depends(get_queue_service)]
MissionServiceDep = Annotated[MissionService, Depends(get_mission_service)]
EventServiceDep = Annotated[TwinEventService, Depends(get_event_service)]
OrchestrationServiceDep = Annotated[
    OrchestrationService, Depends(get_orchestration_service)
]
