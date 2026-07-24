"""Twin event log service."""

import logging
from typing import Any, Dict, List, Optional

from app.db.models import TwinEventModel
from app.integrations.messaging import EventPublisher
from app.repositories.events import EventRepository

logger = logging.getLogger(__name__)


class TwinEventService:
    """Records and queries the twin's append-only event log.

    Events are written in the same unit of work as the state change they
    describe, so log and state can never diverge (outbox-pattern ready).
    """

    def __init__(
        self, events: EventRepository, publisher: Optional[EventPublisher] = None
    ) -> None:
        self._events = events
        self._publisher = publisher

    def record(
        self,
        entity_type: str,
        entity_id: str,
        event_type: str,
        detail: Optional[Dict[str, Any]] = None,
    ) -> TwinEventModel:
        """Append one event to the log and mirror it to EventBridge."""
        event = TwinEventModel(
            entity_type=entity_type,
            entity_id=entity_id,
            event_type=event_type,
            detail=detail,
        )
        logger.debug("twin event %s %s %s", entity_type, entity_id, event_type)
        created = self._events.add(event)
        if self._publisher is not None:
            self._publisher.publish(
                event_type,
                {"entity_type": entity_type, "entity_id": entity_id, **(detail or {})},
            )
        return created

    def history(
        self, entity_id: Optional[str] = None, limit: int = 100
    ) -> List[TwinEventModel]:
        """Newest-first event history, optionally for one entity."""
        return self._events.list(entity_id=entity_id, limit=limit)
