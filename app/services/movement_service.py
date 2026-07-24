"""Vehicle movement finalization: depart and arrive.

Pure synchronous business logic, no SimPy/threading/real time anywhere in
this module — MovementSimulator calls it from a background thread using its
own DB session, and tests call it directly with zero timing involved.
"""

import logging
from datetime import datetime, timezone

from app.domain.enums import MissionStatus, VehicleStatus
from app.domain.exceptions import NotFoundError
from app.domain.state_machine import (
    validate_mission_transition,
    validate_vehicle_transition,
)
from app.repositories.bays import BayRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.vehicles import VehicleRepository
from app.services.allocation_service import AllocationService
from app.services.events import TwinEventService

logger = logging.getLogger(__name__)


class MovementService:
    """Finalizes the two edges of a vehicle's journey: leaving its current
    bay (and draining the queue behind it) and arriving at its mission
    destination."""

    def __init__(
        self,
        vehicles: VehicleRepository,
        missions: MissionRepository,
        bays: BayRepository,
        queues: QueueRepository,
        allocation: AllocationService,
        events: TwinEventService,
    ) -> None:
        self._vehicles = vehicles
        self._missions = missions
        self._bays = bays
        self._queues = queues
        self._allocation = allocation
        self._events = events

    def depart(self, vin: str) -> None:
        """READY -> MOVING, and the vehicle's active mission ASSIGNED ->
        MOVING alongside it. Releases whatever bay `vin` occupied and
        drains the station's queue into it, if anyone's waiting."""
        vehicle = self._vehicles.get_by_vin(vin)
        if vehicle is None:
            raise NotFoundError(f"Vehicle {vin!r} not found")
        validate_vehicle_transition(vehicle.status, VehicleStatus.MOVING)
        old_status = vehicle.status
        vehicle.status = VehicleStatus.MOVING

        if vehicle.mission_id is not None:
            mission = self._missions.get_by_mission_id(vehicle.mission_id)
            if mission is not None:
                validate_mission_transition(mission.status, MissionStatus.MOVING)
                mission.status = MissionStatus.MOVING
                self._missions.save(mission)

        self._vehicles.save(vehicle)
        self._events.record(
            "vehicle",
            vin,
            "STATUS_CHANGED",
            {"old": old_status.value, "new": VehicleStatus.MOVING.value},
        )
        self._allocation.release_and_drain(vin)
        logger.info("Vehicle %s departed", vin)

    def arrive(self, vin: str, mission_id: str) -> None:
        """Vehicle physically arrives at its mission destination: complete
        the mission and update the twin (location/status/queued_at).

        Bay/queue occupancy is not re-touched here — it was already
        reserved by AllocationService.reserve() at mission-creation time.
        """
        vehicle = self._vehicles.get_by_vin(vin)
        mission = self._missions.get_by_mission_id(mission_id)
        if vehicle is None or mission is None:
            raise NotFoundError(f"Vehicle {vin!r} or mission {mission_id!r} not found")

        destination = mission.destination
        bay = self._bays.get_by_name(destination)
        queue = self._queues.get_by_name(destination) if bay is None else None
        if bay is not None:
            owning_station = bay.station_name
            new_status = VehicleStatus.PROCESSING
        elif queue is not None:
            owning_station = queue.station_name
            new_status = VehicleStatus.WAITING
        else:
            # Legacy station-direct mission (station has no bays/queues).
            owning_station = destination
            new_status = VehicleStatus.WAITING

        validate_vehicle_transition(vehicle.status, new_status)
        validate_mission_transition(mission.status, MissionStatus.COMPLETED)

        old_status = vehicle.status
        vehicle.status = new_status
        vehicle.current_location = owning_station
        vehicle.destination = None
        vehicle.mission_id = None
        vehicle.queued_at = (
            datetime.now(timezone.utc)
            if new_status is VehicleStatus.WAITING and queue is not None
            else None
        )
        self._vehicles.save(vehicle)

        mission.status = MissionStatus.COMPLETED
        mission.completed_at = datetime.now(timezone.utc)
        self._missions.save(mission)

        self._events.record(
            "mission",
            mission_id,
            "MISSION_COMPLETED",
            {"vin": vin, "destination": destination},
        )
        self._events.record(
            "vehicle",
            vin,
            "STATUS_CHANGED",
            {"old": old_status.value, "new": new_status.value},
        )
        logger.info(
            "Vehicle %s arrived at %s (mission %s)", vin, destination, mission_id
        )
