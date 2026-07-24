"""Vehicle repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import VehicleModel
from app.domain.enums import VehicleStatus


class VehicleRepository:
    """Persistence operations for vehicles."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, vehicle: VehicleModel) -> VehicleModel:
        """Stage a new vehicle; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(vehicle)
        self._db.flush()
        return vehicle

    def get_by_vin(self, vin: str) -> Optional[VehicleModel]:
        return self._db.scalar(select(VehicleModel).where(VehicleModel.vin == vin))

    def list_all(self) -> List[VehicleModel]:
        return list(self._db.scalars(select(VehicleModel)).all())

    def save(self, vehicle: VehicleModel) -> VehicleModel:
        """Flush pending changes on a tracked vehicle (no commit)."""
        self._db.flush()
        return vehicle

    def oldest_waiting_at(self, station_name: str) -> Optional[VehicleModel]:
        """The longest-queued vehicle waiting at this station, if any.

        queued_at IS NOT NULL disambiguates "genuinely queued" from any
        other reason a vehicle happens to be WAITING (freshly registered,
        recovered from FAULTED). FOR UPDATE SKIP LOCKED for the same reason
        as bay allocation: a concurrent drain must not double-dispatch the
        same waiter.
        """
        stmt = (
            select(VehicleModel)
            .where(
                VehicleModel.current_location == station_name,
                VehicleModel.status == VehicleStatus.WAITING,
                VehicleModel.queued_at.is_not(None),
            )
            .order_by(VehicleModel.queued_at.asc())
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        return self._db.scalar(stmt)
