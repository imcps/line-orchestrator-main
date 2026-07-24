"""Process-completion orchestration (Milestone 2).

When MES reports a vehicle finished a process step, decide where it goes
next and create the movement mission. Routing truth comes from the
MesClient protocol; the twin is verified before any decision is made.
"""

import logging
from dataclasses import dataclass
from typing import Optional

from app.domain.enums import VehicleStatus
from app.domain.exceptions import InvalidOperationError, NotFoundError
from app.domain.state_machine import validate_vehicle_transition
from app.integrations.mes import MesClient
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.mission import MissionCreate
from app.services.allocation_service import AllocationService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProcessCompleteResult:
    """Outcome of a process-completion decision."""

    next_station: Optional[str]
    mission_created: bool
    mission_id: Optional[str]
    allocated_bay: Optional[str] = None
    allocated_queue: Optional[str] = None


class OrchestrationService:
    """Decides vehicle routing when a process step completes."""

    def __init__(
        self,
        vehicles: VehicleRepository,
        stations: StationRepository,
        missions: MissionService,
        mes: MesClient,
        events: TwinEventService,
        allocation: AllocationService,
    ) -> None:
        self._vehicles = vehicles
        self._stations = stations
        self._missions = missions
        self._mes = mes
        self._events = events
        self._allocation = allocation

    def process_complete(self, vin: str, station: str) -> ProcessCompleteResult:
        """Handle 'vehicle finished processing at station'.

        Twin-consistency guard: the vehicle must actually be at the
        reported station. Terminal station -> vehicle COMPLETE, no mission.
        Otherwise -> mission to the next station per MES.
        """
        vehicle = self._vehicles.get_by_vin(vin)
        if vehicle is None:
            raise NotFoundError(f"Vehicle {vin!r} not found")
        if self._stations.get_by_name(station) is None:
            raise NotFoundError(f"Station {station!r} not found")
        if vehicle.current_location != station:
            raise InvalidOperationError(
                f"Twin conflict: vehicle {vin!r} is at "
                f"{vehicle.current_location!r}, not {station!r}"
            )

        self._events.record("vehicle", vin, "PROCESS_COMPLETED", {"station": station})
        next_station = self._mes.next_process(vin, station)

        if next_station is None:
            # End of flow: the vehicle is finished.
            validate_vehicle_transition(vehicle.status, VehicleStatus.COMPLETE)
            old_status = vehicle.status
            vehicle.status = VehicleStatus.COMPLETE
            self._vehicles.save(vehicle)
            self._events.record(
                "vehicle",
                vin,
                "STATUS_CHANGED",
                {"old": old_status.value, "new": VehicleStatus.COMPLETE.value},
            )
            logger.info("Vehicle %s completed the production flow", vin)
            return ProcessCompleteResult(None, False, None)

        if self._stations.get_by_name(next_station) is None:
            raise NotFoundError(
                f"Station {next_station!r} not registered — cannot route {vin!r}"
            )
        allocation = self._allocation.reserve(vin, next_station)
        mission = self._missions.create(
            MissionCreate(
                vehicle_vin=vin,
                source=station,
                destination=allocation.target or next_station,
            )
        )
        return ProcessCompleteResult(
            next_station=next_station,
            mission_created=True,
            mission_id=mission.mission_id,
            allocated_bay=allocation.target if allocation.kind == "bay" else None,
            allocated_queue=allocation.target if allocation.kind == "queue" else None,
        )
