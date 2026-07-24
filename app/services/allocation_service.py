"""Bay Allocation Engine (Milestone 3) + Queue Engine (Milestone 4).

Bay-first, queue-fallback, congestion-else-422. Stations with no bays and
no queue registered at all are legacy passthrough (kind="none") — the
mission still routes straight to the station name, exactly like before
these milestones existed.
"""

import logging
from dataclasses import dataclass
from typing import Literal, Optional

from app.domain.enums import BayStatus
from app.domain.exceptions import InvalidOperationError
from app.repositories.bays import BayRepository
from app.repositories.queues import QueueRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.mission import MissionCreate
from app.services.events import TwinEventService
from app.services.mission_service import MissionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AllocationResult:
    """Outcome of reserving space for a vehicle at a destination station."""

    kind: Literal["bay", "queue", "none"]
    target: Optional[str]


class AllocationService:
    """Reserves bay/queue capacity at a destination station and drains
    queues when a bay frees up."""

    def __init__(
        self,
        bays: BayRepository,
        queues: QueueRepository,
        vehicles: VehicleRepository,
        missions: MissionService,
        events: TwinEventService,
    ) -> None:
        self._bays = bays
        self._queues = queues
        self._vehicles = vehicles
        self._missions = missions
        self._events = events

    def reserve(self, vin: str, station_name: str) -> AllocationResult:
        """Claim a bay, else a queue slot, else raise congestion (422).

        Reservation happens now, not on arrival: a bay is marked OCCUPIED
        and a queue's current_count incremented the instant a mission
        targets it, inside this same transaction, so a concurrent
        allocation can never see it as available during the other
        vehicle's transit window.
        """
        queue = self._queues.get_by_station(station_name)
        if not self._bays.exists_for_station(station_name) and queue is None:
            return AllocationResult("none", None)

        bay = self._bays.find_and_lock_free_bay(station_name)
        if bay is not None:
            bay.occupied_vehicle_vin = vin
            bay.status = BayStatus.OCCUPIED
            self._bays.save(bay)
            self._events.record("bay", bay.bay_name, "BAY_OCCUPIED", {"vin": vin})
            logger.info("Reserved bay %s for %s", bay.bay_name, vin)
            return AllocationResult("bay", bay.bay_name)

        locked_queue = self._queues.lock_by_station(station_name) if queue else None
        if (
            locked_queue is not None
            and locked_queue.current_count < locked_queue.capacity
        ):
            locked_queue.current_count += 1
            self._queues.save(locked_queue)
            self._events.record(
                "queue", locked_queue.queue_name, "VEHICLE_QUEUED", {"vin": vin}
            )
            logger.info("Queued %s at %s", vin, locked_queue.queue_name)
            return AllocationResult("queue", locked_queue.queue_name)

        raise InvalidOperationError(
            f"No bay or queue capacity at {station_name!r} for {vin!r}"
        )

    def release_and_drain(self, vin: str) -> None:
        """Free the bay `vin` is physically departing (no-op if none), then
        redispatch the oldest queued waiter at that station into it.

        occupied_vehicle_vin alone isn't enough to identify "the bay being
        left": a bay a vehicle was just reserved into (for a mission it
        hasn't arrived at yet) also carries occupied_vehicle_vin == vin.
        Comparing station names isn't enough either — a same-station
        queue-to-bay handoff has the vehicle's current_location already
        matching the bay's station *before* arrival, since queues and bays
        share a station name. The one reliable signal is the vehicle's own
        active mission: if its destination still targets this exact bay,
        it hasn't arrived, so the bay isn't being left yet.
        """
        vehicle = self._vehicles.get_by_vin(vin)
        bay = self._bays.get_by_occupied_vehicle(vin)
        if vehicle is None or bay is None or vehicle.destination == bay.bay_name:
            return
        station_name = bay.station_name
        bay.occupied_vehicle_vin = None
        bay.status = BayStatus.FREE
        self._bays.save(bay)
        self._events.record("bay", bay.bay_name, "BAY_RELEASED", {"vin": vin})

        waiter = self._vehicles.oldest_waiting_at(station_name)
        if waiter is None:
            return

        queue = self._queues.lock_by_station(station_name)
        bay.occupied_vehicle_vin = waiter.vin
        bay.status = BayStatus.OCCUPIED
        self._bays.save(bay)
        if queue is not None:
            queue.current_count = max(0, queue.current_count - 1)
            self._queues.save(queue)
        # Same Session identity-map object MissionService.create() will
        # re-fetch by vin below, so this clears alongside destination/
        # status/mission_id in one flush.
        waiter.queued_at = None

        self._missions.create(
            MissionCreate(
                vehicle_vin=waiter.vin, source=station_name, destination=bay.bay_name
            )
        )
        self._events.record("bay", bay.bay_name, "BAY_REASSIGNED", {"vin": waiter.vin})
        logger.info(
            "Drained queue at %s: %s -> %s", station_name, waiter.vin, bay.bay_name
        )
