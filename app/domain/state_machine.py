"""Legal state transitions for twin entities.

An illegal transition in the Digital Twin is data corruption: once the twin
disagrees with the physical line, every downstream decision is wrong. All
status mutations must pass through these guards.
"""

from typing import Dict, FrozenSet

from app.domain.enums import MissionStatus, VehicleStatus
from app.domain.exceptions import InvalidTransitionError

VEHICLE_TRANSITIONS: Dict[VehicleStatus, FrozenSet[VehicleStatus]] = {
    VehicleStatus.WAITING: frozenset(
        {
            VehicleStatus.READY,
            VehicleStatus.PROCESSING,
            VehicleStatus.COMPLETE,
            VehicleStatus.FAULTED,
        }
    ),
    VehicleStatus.READY: frozenset(
        {VehicleStatus.MOVING, VehicleStatus.WAITING, VehicleStatus.FAULTED}
    ),
    VehicleStatus.MOVING: frozenset(
        {VehicleStatus.PROCESSING, VehicleStatus.WAITING, VehicleStatus.FAULTED}
    ),
    VehicleStatus.PROCESSING: frozenset(
        {
            VehicleStatus.READY,
            VehicleStatus.WAITING,
            VehicleStatus.COMPLETE,
            VehicleStatus.FAULTED,
        }
    ),
    VehicleStatus.COMPLETE: frozenset(),
    VehicleStatus.FAULTED: frozenset({VehicleStatus.WAITING}),
}

MISSION_TRANSITIONS: Dict[MissionStatus, FrozenSet[MissionStatus]] = {
    MissionStatus.CREATED: frozenset({MissionStatus.ASSIGNED, MissionStatus.FAILED}),
    MissionStatus.ASSIGNED: frozenset({MissionStatus.MOVING, MissionStatus.FAILED}),
    MissionStatus.MOVING: frozenset({MissionStatus.COMPLETED, MissionStatus.FAILED}),
    MissionStatus.COMPLETED: frozenset(),
    MissionStatus.FAILED: frozenset(),
}


def validate_vehicle_transition(current: VehicleStatus, new: VehicleStatus) -> None:
    """Raise InvalidTransitionError unless current -> new is legal."""
    if new not in VEHICLE_TRANSITIONS[current]:
        raise InvalidTransitionError(
            f"Vehicle cannot transition {current.value} -> {new.value}"
        )


def validate_mission_transition(current: MissionStatus, new: MissionStatus) -> None:
    """Raise InvalidTransitionError unless current -> new is legal."""
    if new not in MISSION_TRANSITIONS[current]:
        raise InvalidTransitionError(
            f"Mission cannot transition {current.value} -> {new.value}"
        )
