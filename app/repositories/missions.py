"""Mission repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MissionModel


class MissionRepository:
    """Persistence operations for missions."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, mission: MissionModel) -> MissionModel:
        """Stage a new mission; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(mission)
        self._db.flush()
        return mission

    def get_by_mission_id(self, mission_id: str) -> Optional[MissionModel]:
        return self._db.scalar(
            select(MissionModel).where(MissionModel.mission_id == mission_id)
        )

    def list_all(self) -> List[MissionModel]:
        return list(self._db.scalars(select(MissionModel)).all())

    def save(self, mission: MissionModel) -> MissionModel:
        """Flush pending changes on a tracked mission (no commit)."""
        self._db.flush()
        return mission
