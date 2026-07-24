"""Mocked MES event stream.

A real MES continuously reports process completions and new vehicles
entering the line; this stands in for that until Milestone 6 replaces
MockMesClient with a real adapter. Runs on its own background thread at a
fixed real-time interval, independently of the request/response cycle —
same pattern as MovementSimulator, its own DB sessions, never the
request-scoped one.
"""

import logging
import random
import threading
import uuid
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.domain.enums import VehicleStatus
from app.domain.exceptions import DomainError
from app.domain.flow import PRODUCTION_FLOW
from app.integrations.avm import SimulatedAvmClient
from app.integrations.mes import MockMesClient
from app.integrations.messaging import CommandQueue
from app.repositories.bays import BayRepository
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.vehicle import VehicleCreate
from app.services.allocation_service import AllocationService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.orchestration_service import OrchestrationService
from app.services.vehicle_service import VehicleService

logger = logging.getLogger(__name__)

# Chance a tick spawns a brand-new vehicle at the first station instead of
# reporting a completion for an existing one — keeps the line fed with new
# work instead of draining to empty once every vehicle reaches DISPATCH.
NEW_VEHICLE_CHANCE = 0.3

ELIGIBLE_STATUSES = (VehicleStatus.WAITING, VehicleStatus.PROCESSING)


class MesStreamSimulator:
    """Periodically emits mocked MES activity at a fixed interval: either a
    new vehicle entering the line, or a random in-flight vehicle finishing
    its current process step."""

    def __init__(
        self,
        command_queue: CommandQueue,
        session_factory: Callable[[], Session],
        interval_seconds: float = 5.0,
    ) -> None:
        self._commands = command_queue
        self._session_factory = session_factory
        self._interval = interval_seconds
        self._stop_event: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Spawn the background thread."""
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info("MesStreamSimulator started (interval=%ss)", self._interval)

    def stop(self) -> None:
        """Signal the loop to stop and join with a bounded timeout."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        logger.info("MesStreamSimulator stopped")

    def _run(self) -> None:
        assert self._stop_event is not None
        while not self._stop_event.wait(self._interval):
            self.tick()

    def tick(self) -> None:
        """Run one iteration: spawn a vehicle or report a completion.

        Public so tests (and a manual "step once" debug hook) can drive it
        directly without waiting on the real interval.
        """
        db = self._session_factory()
        try:
            stations = StationRepository(db)
            vehicles = VehicleRepository(db)

            first_station = PRODUCTION_FLOW[0] if PRODUCTION_FLOW else None
            if (
                first_station is not None
                and stations.get_by_name(first_station) is None
            ):
                first_station = None

            candidates = [
                v
                for v in vehicles.list_all()
                if v.status in ELIGIBLE_STATUSES and v.current_location is not None
            ]

            if first_station is not None and (
                not candidates or random.random() < NEW_VEHICLE_CHANCE
            ):
                self._spawn_vehicle(db, first_station)
                return
            if not candidates:
                return
            vehicle = random.choice(candidates)
            assert vehicle.current_location is not None  # filtered above
            self._report_process_complete(db, vehicle.vin, vehicle.current_location)
        except Exception:
            logger.exception("MesStreamSimulator: tick failed")
        finally:
            db.close()

    def _spawn_vehicle(self, db: Session, station: str) -> None:
        events = TwinEventService(EventRepository(db))
        vehicle_service = VehicleService(VehicleRepository(db), events)
        vin = f"CAR{uuid.uuid4().hex[:6].upper()}"
        vehicle_service.register(VehicleCreate(vin=vin, current_location=station))
        db.commit()
        logger.info("[mock-mes] new vehicle %s entered the line at %s", vin, station)

    def _report_process_complete(self, db: Session, vin: str, station: str) -> None:
        vehicles = VehicleRepository(db)
        stations = StationRepository(db)
        bays = BayRepository(db)
        queues = QueueRepository(db)
        missions_repo = MissionRepository(db)
        events = TwinEventService(EventRepository(db))
        mission_service = MissionService(
            missions_repo,
            vehicles,
            stations,
            SimulatedAvmClient(self._commands),
            events,
            bays,
            queues,
        )
        allocation = AllocationService(bays, queues, vehicles, mission_service, events)
        orchestration = OrchestrationService(
            vehicles, stations, mission_service, MockMesClient(), events, allocation
        )
        try:
            result = orchestration.process_complete(vin, station)
        except DomainError as exc:
            # Expected business outcome (twin conflict, illegal transition,
            # bay/queue congestion) — not a bug, just skip this tick.
            db.rollback()
            logger.info("[mock-mes] %s at %s not reportable yet: %s", vin, station, exc)
            return
        db.commit()
        logger.info(
            "[mock-mes] %s finished at %s -> %s", vin, station, result.next_station
        )
