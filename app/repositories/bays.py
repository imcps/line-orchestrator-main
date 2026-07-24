"""Bay repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import BayModel
from app.domain.enums import BayStatus


class BayRepository:
    """Persistence operations for processing bays."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, bay: BayModel) -> BayModel:
        """Stage a new bay; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(bay)
        self._db.flush()
        return bay

    def get_by_name(self, bay_name: str) -> Optional[BayModel]:
        return self._db.scalar(select(BayModel).where(BayModel.bay_name == bay_name))

    def list_all(self) -> List[BayModel]:
        return list(self._db.scalars(select(BayModel)).all())

    def list_by_station(self, station_name: str) -> List[BayModel]:
        return list(
            self._db.scalars(
                select(BayModel).where(BayModel.station_name == station_name)
            ).all()
        )

    def save(self, bay: BayModel) -> BayModel:
        """Flush pending changes on a tracked bay (no commit)."""
        self._db.flush()
        return bay

    def exists_for_station(self, station_name: str) -> bool:
        """Whether any bay is registered at this station (bay-engine scope
        check — stations with none are legacy passthrough)."""
        return (
            self._db.scalar(
                select(BayModel.id)
                .where(BayModel.station_name == station_name)
                .limit(1)
            )
            is not None
        )

    def find_and_lock_free_bay(self, station_name: str) -> Optional[BayModel]:
        """Claim one free bay at the station, or None if all are busy.

        FOR UPDATE SKIP LOCKED: any free bay will do, so a concurrent
        request already holding a lock on one candidate is skipped rather
        than blocked on — this is what prevents two requests from ever
        allocating the same bay. Silently a no-op on SQLite (dev/tests),
        a real row lock on PostgreSQL (prod).
        """
        stmt = (
            select(BayModel)
            .where(
                BayModel.station_name == station_name, BayModel.status == BayStatus.FREE
            )
            .order_by(BayModel.bay_name)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        return self._db.scalar(stmt)

    def get_by_occupied_vehicle(self, vin: str) -> Optional[BayModel]:
        return self._db.scalar(
            select(BayModel).where(BayModel.occupied_vehicle_vin == vin)
        )
