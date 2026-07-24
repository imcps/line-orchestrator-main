"""Station repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import StationModel


class StationRepository:
    """Persistence operations for stations."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, station: StationModel) -> StationModel:
        """Stage a new station; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(station)
        self._db.flush()
        return station

    def get_by_name(self, station_name: str) -> Optional[StationModel]:
        return self._db.scalar(
            select(StationModel).where(StationModel.station_name == station_name)
        )

    def list_all(self) -> List[StationModel]:
        return list(self._db.scalars(select(StationModel)).all())
