"""Mock-AWS integration boundary (EventBridge + SQS-shaped seams).

Business logic depends only on these Protocols, exactly like AvmClient and
MesClient. A real boto3 EventBridge/SQS client is a drop-in swap later —
same call sites, same shapes (detail_type/detail for events, plain dict
messages for commands).
"""

import logging
import threading
from collections import deque
from typing import Any, Deque, Dict, List, Protocol

logger = logging.getLogger(__name__)


class EventPublisher(Protocol):
    """What the twin event log needs from EventBridge — nothing more."""

    def publish(self, detail_type: str, detail: Dict[str, Any]) -> None:
        """Publish one event, mirroring EventBridge's PutEvents shape."""
        ...


class InMemoryEventPublisher:
    """Mock EventBridge outbox. Logs and keeps an in-memory list for
    introspection/tests. Stand-in until a real boto3 client replaces it."""

    def __init__(self) -> None:
        self.published: List[Dict[str, Any]] = []

    def publish(self, detail_type: str, detail: Dict[str, Any]) -> None:
        entry = {"detail_type": detail_type, "detail": detail}
        self.published.append(entry)
        logger.info("[mock-eventbridge] %s %s", detail_type, detail)


class CommandQueue(Protocol):
    """What the AVM boundary needs from SQS — nothing more."""

    def send(self, message: Dict[str, Any]) -> None:
        """Enqueue one movement command."""
        ...

    def receive(self, max_messages: int = 1) -> List[Dict[str, Any]]:
        """Dequeue up to max_messages commands."""
        ...

    def delete(self, handle: str) -> None:
        """Acknowledge a delivered message (no-op: receive() already
        removed it from this in-memory stand-in)."""
        ...


class InMemoryCommandQueue:
    """Mock SQS. Thread-safe deque: the producer is a request thread (via
    SimulatedAvmClient.send_mission), the consumer is the
    MovementSimulator's background thread. Must be a single shared instance
    per app (app.state.command_queue), not a fresh instance per DI call —
    otherwise messages sent during a request would never reach the
    simulator's queue instance.
    """

    def __init__(self) -> None:
        self._queue: Deque[Dict[str, Any]] = deque()
        self._lock = threading.Lock()

    def send(self, message: Dict[str, Any]) -> None:
        with self._lock:
            self._queue.append(message)

    def receive(self, max_messages: int = 1) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                self._queue.popleft()
                for _ in range(min(max_messages, len(self._queue)))
            ]

    def delete(self, handle: str) -> None:
        pass
