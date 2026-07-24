"""AVM (Autonomous Vehicle Movement) integration boundary.

Business logic depends only on the AvmClient protocol; the real
HTTP/gRPC client (Milestone 5) replaces MockAvmClient without touching
services.
"""

import logging
from typing import Dict, Protocol, Union

from app.domain.enums import MissionStatus
from app.integrations.messaging import CommandQueue

logger = logging.getLogger(__name__)


class AvmClient(Protocol):
    """What the orchestrator needs from the AVM system — nothing more."""

    def send_mission(
        self, mission_id: str, vin: str, source: str, destination: str
    ) -> None:
        """Hand a movement request to the AVM system."""
        ...

    def mission_status(self, mission_id: str) -> MissionStatus:
        """Current status of a mission as the AVM system sees it."""
        ...

    def vehicle_status(self, vin: str) -> Dict[str, Union[float, str]]:
        """Live pose/telemetry for a vehicle (x, y, speed, heading)."""
        ...


class MockAvmClient:
    """Accepts every mission instantly. Stand-in until Milestone 5."""

    def send_mission(
        self, mission_id: str, vin: str, source: str, destination: str
    ) -> None:
        logger.info(
            "[mock-avm] accepted mission %s: %s %s -> %s",
            mission_id,
            vin,
            source,
            destination,
        )

    def mission_status(self, mission_id: str) -> MissionStatus:
        return MissionStatus.ASSIGNED

    def vehicle_status(self, vin: str) -> Dict[str, Union[float, str]]:
        return {"vin": vin, "x": 0.0, "y": 0.0, "speed": 0.0, "heading": 0.0}


class SimulatedAvmClient:
    """Milestone 5: a materially more realistic AVM stand-in than
    MockAvmClient. Missions are handed to the async movement simulation
    (SimPy-driven, real elapsed time) instead of completing instantly. A
    real vendor HTTP/gRPC client is a drop-in replacement — same Protocol,
    same call site in MissionService.
    """

    def __init__(self, commands: CommandQueue) -> None:
        self._commands = commands

    def send_mission(
        self, mission_id: str, vin: str, source: str, destination: str
    ) -> None:
        logger.info(
            "[sim-avm] dispatched %s: %s %s -> %s",
            mission_id,
            vin,
            source,
            destination,
        )
        self._commands.send({"mission_id": mission_id, "vin": vin})

    def mission_status(self, mission_id: str) -> MissionStatus:
        # The DB is authoritative for mission status; MovementSimulator
        # writes it directly. This stub exists to satisfy the Protocol.
        return MissionStatus.ASSIGNED

    def vehicle_status(self, vin: str) -> Dict[str, Union[float, str]]:
        # The DB is authoritative for vehicle telemetry; MovementSimulator
        # writes it directly. This stub exists to satisfy the Protocol.
        return {"vin": vin, "x": 0.0, "y": 0.0, "speed": 0.0, "heading": 0.0}
