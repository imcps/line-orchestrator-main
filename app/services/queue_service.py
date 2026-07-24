"""Queue business logic."""

import logging
from typing import List

from sqlalchemy.exc import IntegrityError

from app.db.models import QueueModel
from app.domain.exceptions import DuplicateError, NotFoundError
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.schemas.queue import QueueCreate

logger = logging.getLogger(__name__)


class QueueService:
    """Manages the factory's station queues (one per station, v1)."""

    def __init__(self, queues: QueueRepository, stations: StationRepository) -> None:
        self._queues = queues
        self._stations = stations

    def register(self, payload: QueueCreate) -> QueueModel:
        """Register a new queue; name and station must both be unique."""
        if self._stations.get_by_name(payload.station_name) is None:
            raise NotFoundError(f"Station {payload.station_name!r} not found")
        if self._queues.get_by_name(payload.queue_name) is not None:
            raise DuplicateError(f"Queue {payload.queue_name!r} already exists")
        if self._queues.get_by_station(payload.station_name) is not None:
            raise DuplicateError(
                f"Station {payload.station_name!r} already has a queue"
            )
        queue = QueueModel(
            queue_name=payload.queue_name,
            station_name=payload.station_name,
            capacity=payload.capacity,
        )
        try:
            created = self._queues.add(queue)
        except IntegrityError as exc:
            # Concurrent insert between the existence check and the flush;
            # the DB unique constraints are the authority.
            raise DuplicateError(
                f"Queue {payload.queue_name!r} already exists"
            ) from exc
        logger.info(
            "Registered queue %s at %s (capacity %d)",
            created.queue_name,
            created.station_name,
            created.capacity,
        )
        return created

    def get(self, queue_name: str) -> QueueModel:
        """Fetch a queue by name."""
        queue = self._queues.get_by_name(queue_name)
        if queue is None:
            raise NotFoundError(f"Queue {queue_name!r} not found")
        return queue

    def list_all(self) -> List[QueueModel]:
        """All registered queues."""
        return self._queues.list_all()
