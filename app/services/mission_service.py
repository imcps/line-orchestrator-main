"""Mission business logic.

Creates AV movement missions and hands them to the AVM system through the
AvmClient protocol. Driving belongs to the vendor; this service owns
the movement *request* and keeps the twin consistent.
"""

import logging
import uuid
from typing import List

from app.db.models import MissionModel
from app.domain.enums import MissionStatus, VehicleStatus
from app.domain.exceptions import InvalidOperationError, NotFoundError
from app.domain.state_machine import (
    validate_mission_transition,
    validate_vehicle_transition,
)
from app.integrations.avm import AvmClient
from app.repositories.bays import BayRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.mission import MissionCreate
from app.services.events import TwinEventService

logger = logging.getLogger(__name__)


def _new_mission_id() -> str:
    return f"MSN-{uuid.uuid4().hex[:8].upper()}"


class MissionService:
    """Creates and tracks AV movement missions."""

    def __init__(
        self,
        missions: MissionRepository,
        vehicles: VehicleRepository,
        stations: StationRepository,
        avm: AvmClient,
        events: TwinEventService,
        bays: BayRepository,
        queues: QueueRepository,
    ) -> None:
        self._missions = missions
        self._vehicles = vehicles
        self._stations = stations
        self._avm = avm
        self._events = events
        self._bays = bays
        self._queues = queues

    def _destination_known(self, name: str) -> bool:
        """A mission's destination may be a station, a bay, or a queue —
        whichever the AVM should navigate to precisely. Source is always a
        station name (a vehicle's current_location never is)."""
        return (
            self._stations.get_by_name(name) is not None
            or self._bays.get_by_name(name) is not None
            or self._queues.get_by_name(name) is not None
        )

    def create(self, payload: MissionCreate) -> MissionModel:
        """Create a mission, dispatch it to the AVM system, update the twin.

        All of it happens in one unit of work: if any step fails, nothing
        is persisted. The vehicle's state machine gates eligibility (a
        MOVING or COMPLETE vehicle cannot accept a new mission).
        """
        vehicle = self._vehicles.get_by_vin(payload.vehicle_vin)
        if vehicle is None:
            raise NotFoundError(f"Vehicle {payload.vehicle_vin!r} not found")
        # Source is always the vehicle's current station; destination may
        # additionally be a bay or queue (see _destination_known).
        if self._stations.get_by_name(payload.source) is None:
            raise NotFoundError(f"Station {payload.source!r} not found")
        if not self._destination_known(payload.destination):
            raise NotFoundError(f"Destination {payload.destination!r} not found")
        if payload.source == payload.destination:
            raise InvalidOperationError("Source and destination must differ")
        # Gate on the state machine before mutating anything.
        validate_vehicle_transition(vehicle.status, VehicleStatus.READY)

        mission = MissionModel(
            mission_id=_new_mission_id(),
            vehicle_vin=payload.vehicle_vin,
            source=payload.source,
            destination=payload.destination,
            status=MissionStatus.CREATED,
        )
        created = self._missions.add(mission)

        self._avm.send_mission(
            created.mission_id,
            payload.vehicle_vin,
            payload.source,
            payload.destination,
        )
        validate_mission_transition(created.status, MissionStatus.ASSIGNED)
        created.status = MissionStatus.ASSIGNED

        old_status = vehicle.status
        vehicle.destination = payload.destination
        vehicle.mission_id = created.mission_id
        vehicle.status = VehicleStatus.READY
        self._vehicles.save(vehicle)

        self._events.record(
            "mission",
            created.mission_id,
            "MISSION_CREATED",
            {
                "vin": payload.vehicle_vin,
                "source": payload.source,
                "destination": payload.destination,
            },
        )
        self._events.record(
            "vehicle",
            vehicle.vin,
            "STATUS_CHANGED",
            {"old": old_status.value, "new": VehicleStatus.READY.value},
        )
        logger.info(
            "Mission %s assigned: %s %s -> %s",
            created.mission_id,
            created.vehicle_vin,
            created.source,
            created.destination,
        )
        return created

    def get(self, mission_id: str) -> MissionModel:
        """Fetch a mission by its public id."""
        mission = self._missions.get_by_mission_id(mission_id)
        if mission is None:
            raise NotFoundError(f"Mission {mission_id!r} not found")
        return mission

    def list_all(self) -> List[MissionModel]:
        """All missions."""
        return self._missions.list_all()
