"""Vehicle business logic."""

import logging
from typing import List

from sqlalchemy.exc import IntegrityError

from app.db.models import VehicleModel
from app.domain.exceptions import DuplicateError, NotFoundError
from app.repositories.vehicles import VehicleRepository
from app.schemas.vehicle import VehicleCreate
from app.services.events import TwinEventService

logger = logging.getLogger(__name__)


class VehicleService:
    """Registers and tracks vehicles in the Digital Twin."""

    def __init__(self, vehicles: VehicleRepository, events: TwinEventService) -> None:
        self._vehicles = vehicles
        self._events = events

    def register(self, payload: VehicleCreate) -> VehicleModel:
        """Register a new vehicle; VIN must be unique."""
        if self._vehicles.get_by_vin(payload.vin) is not None:
            raise DuplicateError(f"Vehicle with VIN {payload.vin!r} already exists")
        vehicle = VehicleModel(
            vin=payload.vin,
            current_location=payload.current_location,
            status=payload.status,
            x_coordinate=payload.x_coordinate,
            y_coordinate=payload.y_coordinate,
        )
        try:
            created = self._vehicles.add(vehicle)
        except IntegrityError as exc:
            # Concurrent insert between the existence check and the flush;
            # the DB unique constraint is the authority.
            raise DuplicateError(
                f"Vehicle with VIN {payload.vin!r} already exists"
            ) from exc
        self._events.record(
            "vehicle",
            created.vin,
            "VEHICLE_REGISTERED",
            {"location": created.current_location, "status": created.status.value},
        )
        logger.info(
            "Registered vehicle %s at %s", created.vin, created.current_location
        )
        return created

    def get(self, vin: str) -> VehicleModel:
        """Fetch a vehicle by VIN."""
        vehicle = self._vehicles.get_by_vin(vin)
        if vehicle is None:
            raise NotFoundError(f"Vehicle {vin!r} not found")
        return vehicle

    def list_all(self) -> List[VehicleModel]:
        """All vehicles currently tracked by the Digital Twin."""
        return self._vehicles.list_all()
