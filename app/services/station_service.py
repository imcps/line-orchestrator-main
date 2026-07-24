"""Station business logic."""

import logging
from typing import List

from sqlalchemy.exc import IntegrityError

from app.db.models import StationModel
from app.domain.exceptions import DuplicateError, NotFoundError
from app.repositories.stations import StationRepository
from app.schemas.station import StationCreate

logger = logging.getLogger(__name__)


class StationService:
    """Manages the factory's process stations."""

    def __init__(self, stations: StationRepository) -> None:
        self._stations = stations

    def register(self, payload: StationCreate) -> StationModel:
        """Register a new station; name must be unique."""
        if self._stations.get_by_name(payload.station_name) is not None:
            raise DuplicateError(f"Station {payload.station_name!r} already exists")
        station = StationModel(
            station_name=payload.station_name,
            x_coordinate=payload.x_coordinate,
            y_coordinate=payload.y_coordinate,
            status=payload.status,
            capacity=payload.capacity,
        )
        try:
            created = self._stations.add(station)
        except IntegrityError as exc:
            # Concurrent insert between the existence check and the flush;
            # the DB unique constraint is the authority.
            raise DuplicateError(
                f"Station {payload.station_name!r} already exists"
            ) from exc
        logger.info("Registered station %s", created.station_name)
        return created

    def get(self, station_name: str) -> StationModel:
        """Fetch a station by name."""
        station = self._stations.get_by_name(station_name)
        if station is None:
            raise NotFoundError(f"Station {station_name!r} not found")
        return station

    def list_all(self) -> List[StationModel]:
        """All registered stations."""
        return self._stations.list_all()
