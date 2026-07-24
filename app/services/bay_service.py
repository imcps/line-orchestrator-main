"""Bay business logic."""

import logging
from typing import List

from sqlalchemy.exc import IntegrityError

from app.db.models import BayModel
from app.domain.exceptions import DuplicateError, NotFoundError
from app.repositories.bays import BayRepository
from app.repositories.stations import StationRepository
from app.schemas.bay import BayCreate

logger = logging.getLogger(__name__)


class BayService:
    """Manages the factory's processing bays."""

    def __init__(self, bays: BayRepository, stations: StationRepository) -> None:
        self._bays = bays
        self._stations = stations

    def register(self, payload: BayCreate) -> BayModel:
        """Register a new bay; name must be unique, station must exist."""
        if self._stations.get_by_name(payload.station_name) is None:
            raise NotFoundError(f"Station {payload.station_name!r} not found")
        if self._bays.get_by_name(payload.bay_name) is not None:
            raise DuplicateError(f"Bay {payload.bay_name!r} already exists")
        bay = BayModel(bay_name=payload.bay_name, station_name=payload.station_name)
        try:
            created = self._bays.add(bay)
        except IntegrityError as exc:
            # Concurrent insert between the existence check and the flush;
            # the DB unique constraint is the authority.
            raise DuplicateError(f"Bay {payload.bay_name!r} already exists") from exc
        logger.info("Registered bay %s at %s", created.bay_name, created.station_name)
        return created

    def get(self, bay_name: str) -> BayModel:
        """Fetch a bay by name."""
        bay = self._bays.get_by_name(bay_name)
        if bay is None:
            raise NotFoundError(f"Bay {bay_name!r} not found")
        return bay

    def list_all(self) -> List[BayModel]:
        """All registered bays."""
        return self._bays.list_all()
