"""Queue repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import QueueModel


class QueueRepository:
    """Persistence operations for station queues."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, queue: QueueModel) -> QueueModel:
        """Stage a new queue; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(queue)
        self._db.flush()
        return queue

    def get_by_name(self, queue_name: str) -> Optional[QueueModel]:
        return self._db.scalar(
            select(QueueModel).where(QueueModel.queue_name == queue_name)
        )

    def get_by_station(self, station_name: str) -> Optional[QueueModel]:
        """Plain read, no lock — used only for the "is this station
        allocation-managed" scope check, not the reserve/drain read-modify-
        write (see lock_by_station)."""
        return self._db.scalar(
            select(QueueModel).where(QueueModel.station_name == station_name)
        )

    def lock_by_station(self, station_name: str) -> Optional[QueueModel]:
        """Lock the station's queue row for a capacity read-modify-write.

        Plain blocking FOR UPDATE (no skip_locked): there is exactly one
        queue per station and current_count is a counter, so a concurrent
        writer must wait and see the freshly committed count, never skip
        past it. Silently a no-op on SQLite (dev/tests), a real row lock on
        PostgreSQL (prod).
        """
        stmt = (
            select(QueueModel)
            .where(QueueModel.station_name == station_name)
            .with_for_update()
        )
        return self._db.scalar(stmt)

    def list_all(self) -> List[QueueModel]:
        return list(self._db.scalars(select(QueueModel)).all())

    def save(self, queue: QueueModel) -> QueueModel:
        """Flush pending changes on a tracked queue (no commit)."""
        self._db.flush()
        return queue
