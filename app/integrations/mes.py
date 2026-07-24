"""MES integration boundary.

MES is the source of truth for production processes. Business logic depends
only on the MesClient protocol; the real adapter (Milestone 6) replaces
MockMesClient without touching services.
"""

import logging
from typing import Optional, Protocol

from app.domain import flow

logger = logging.getLogger(__name__)


class MesClient(Protocol):
    """What the orchestrator needs from MES — nothing more."""

    def vehicle_completed_process(self, vin: str, station: str) -> None:
        """Notify MES that a vehicle finished a process step."""
        ...

    def next_process(self, vin: str, station: str) -> Optional[str]:
        """Next station for the vehicle; None when the flow is finished."""
        ...

    def quality_result(self, vin: str) -> str:
        """Latest quality verdict for a vehicle."""
        ...


class MockMesClient:
    """Routes along the static production-line flow. Stand-in until Milestone 6."""

    def vehicle_completed_process(self, vin: str, station: str) -> None:
        logger.info("[mock-mes] %s completed process at %s", vin, station)

    def next_process(self, vin: str, station: str) -> Optional[str]:
        return flow.next_station(station)

    def quality_result(self, vin: str) -> str:
        return "PASS"
