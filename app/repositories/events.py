"""Twin event repository (data access, no business logic)."""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TwinEventModel


class EventRepository:
    """Persistence operations for the append-only twin event log."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, event: TwinEventModel) -> TwinEventModel:
        """Stage a new event; flush assigns the id. Commit is owned by
        the request-scoped unit of work, never by the repository."""
        self._db.add(event)
        self._db.flush()
        return event

    def list(
        self, entity_id: Optional[str] = None, limit: int = 100
    ) -> List[TwinEventModel]:
        stmt = select(TwinEventModel).order_by(TwinEventModel.id.desc()).limit(limit)
        if entity_id is not None:
            stmt = stmt.where(TwinEventModel.entity_id == entity_id)
        return list(self._db.scalars(stmt).all())
