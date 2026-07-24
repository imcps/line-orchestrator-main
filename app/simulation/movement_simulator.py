"""SimPy-driven Digital Twin movement simulation.

Consumes movement commands off the mock-SQS CommandQueue (enqueued by
SimulatedAvmClient.send_mission) and drives each vehicle from its source to
its destination station over real (scaled) time, updating position/speed/
heading along the way, then finalizes arrival. Runs on one dedicated
background thread with its own SimPy RealtimeEnvironment — never the
request-scoped DB session, never the request thread. This is what lets
GET /vehicles show a vehicle visibly moving between stations instead of
teleporting the instant a mission is created.
"""

import logging
import math
import threading
from typing import Any, Callable, Dict, Generator, Optional, Tuple

import simpy.rt
from sqlalchemy.orm import Session

from app.domain.enums import VehicleStatus
from app.integrations.avm import SimulatedAvmClient
from app.integrations.messaging import CommandQueue
from app.repositories.bays import BayRepository
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.services.allocation_service import AllocationService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.movement_service import MovementService

logger = logging.getLogger(__name__)

MIN_SPEED = (
    5.0  # distance units / second — floor so zero-distance legs don't divide by zero
)
TRAVEL_SPEED = 20.0  # distance units / second, constant for all vehicles in v1
INTERPOLATION_STEPS = 4


class MovementSimulator:
    """Background driver for the Digital Twin's vehicle movement."""

    def __init__(
        self,
        command_queue: CommandQueue,
        session_factory: Callable[[], Session],
        speed_factor: float = 1.0,
        poll_interval: float = 0.5,
        dispatch_delay: float = 1.5,
    ) -> None:
        self._commands = command_queue
        self._session_factory = session_factory
        self._speed_factor = speed_factor
        self._poll_interval = poll_interval
        self._dispatch_delay = dispatch_delay
        self._stop_event: Optional[threading.Event] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Spawn the background thread running the SimPy environment."""
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info("MovementSimulator started (speed_factor=%s)", self._speed_factor)

    def stop(self) -> None:
        """Signal the poll loop to stop and join with a bounded timeout."""
        if self._stop_event is not None:
            self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
        logger.info("MovementSimulator stopped")

    def _run(self) -> None:
        env = simpy.rt.RealtimeEnvironment(
            factor=1.0 / self._speed_factor, strict=False
        )
        env.process(self._poll_loop(env))
        env.run()

    def _poll_loop(
        self, env: simpy.rt.RealtimeEnvironment
    ) -> Generator[simpy.Event, None, None]:
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            yield env.timeout(self._poll_interval)
            for message in self._commands.receive(max_messages=10):
                env.process(self._handle_command(env, message))

    def _handle_command(
        self, env: simpy.rt.RealtimeEnvironment, message: Dict[str, Any]
    ) -> Generator[simpy.Event, None, None]:
        vin = message["vin"]
        mission_id = message["mission_id"]
        try:
            yield env.timeout(self._dispatch_delay)

            db = self._session_factory()
            try:
                movement = self._build_movement_service(db)
                movement.depart(vin)
                mission = MissionRepository(db).get_by_mission_id(mission_id)
                vehicle = VehicleRepository(db).get_by_vin(vin)
                assert mission is not None
                assert vehicle is not None
                start_x, start_y = vehicle.x_coordinate, vehicle.y_coordinate
                end_x, end_y = self._resolve_destination_coords(db, mission.destination)
                db.commit()
            finally:
                db.close()

            distance = math.hypot(end_x - start_x, end_y - start_y)
            duration = max(distance / TRAVEL_SPEED, 0.1)
            heading = math.degrees(math.atan2(end_y - start_y, end_x - start_x))
            speed = max(distance / duration, MIN_SPEED) if distance > 0 else 0.0

            for step in range(1, INTERPOLATION_STEPS + 1):
                yield env.timeout(duration / INTERPOLATION_STEPS)
                fraction = step / INTERPOLATION_STEPS
                db = self._session_factory()
                try:
                    vehicle = VehicleRepository(db).get_by_vin(vin)
                    if vehicle is None:
                        break
                    vehicle.x_coordinate = start_x + (end_x - start_x) * fraction
                    vehicle.y_coordinate = start_y + (end_y - start_y) * fraction
                    vehicle.speed = speed if step < INTERPOLATION_STEPS else 0.0
                    vehicle.heading = heading
                    db.flush()
                    db.commit()
                finally:
                    db.close()

            db = self._session_factory()
            try:
                movement = self._build_movement_service(db)
                movement.arrive(vin, mission_id)
                db.commit()
            finally:
                db.close()
        except Exception:
            logger.exception(
                "MovementSimulator: unexpected error driving %s (mission %s)",
                vin,
                mission_id,
            )
            self._mark_faulted(vin)

    def _resolve_destination_coords(
        self, db: Session, destination: str
    ) -> Tuple[float, float]:
        """Destination may be a bay, a queue, or (legacy) a station name
        directly — resolve to the coordinates of the station that owns it."""
        stations = StationRepository(db)
        bay = BayRepository(db).get_by_name(destination)
        if bay is not None:
            station = stations.get_by_name(bay.station_name)
        else:
            queue = QueueRepository(db).get_by_name(destination)
            station = stations.get_by_name(
                queue.station_name if queue is not None else destination
            )
        if station is None:
            return (0.0, 0.0)
        return (station.x_coordinate, station.y_coordinate)

    def _build_movement_service(self, db: Session) -> MovementService:
        vehicles = VehicleRepository(db)
        missions_repo = MissionRepository(db)
        bays = BayRepository(db)
        queues = QueueRepository(db)
        stations = StationRepository(db)
        events = TwinEventService(EventRepository(db))
        # SimulatedAvmClient (not MockAvmClient): if depart() -> release_and_
        # drain() creates a new mission for a redispatched queued vehicle,
        # that mission must enqueue a movement command too, or the
        # redispatched vehicle would sit at READY forever, never driven.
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
        return MovementService(
            vehicles, missions_repo, bays, queues, allocation, events
        )

    def _mark_faulted(self, vin: str) -> None:
        """Best-effort: a daemon thread has no HTTP layer to bubble this
        error to, so surface it in the twin instead of failing silently."""
        try:
            db = self._session_factory()
            try:
                vehicle = VehicleRepository(db).get_by_vin(vin)
                if vehicle is not None:
                    vehicle.status = VehicleStatus.FAULTED
                    db.flush()
                    db.commit()
            finally:
                db.close()
        except Exception:
            logger.exception("MovementSimulator: failed to mark %s FAULTED", vin)
