"""Domain enumerations for the line orchestration platform."""

from enum import StrEnum


class VehicleStatus(StrEnum):
    """Lifecycle states of a production vehicle on the line."""

    WAITING = "WAITING"
    READY = "READY"
    MOVING = "MOVING"
    PROCESSING = "PROCESSING"
    COMPLETE = "COMPLETE"
    FAULTED = "FAULTED"


class StationStatus(StrEnum):
    """Operational states of a process station."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    FAULTED = "FAULTED"


class BayStatus(StrEnum):
    """Occupancy state of a single processing bay.

    A simple flip owned by AllocationService, not a multi-step workflow —
    deliberately has no transition table in state_machine.py.
    """

    FREE = "FREE"
    OCCUPIED = "OCCUPIED"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"


class MissionStatus(StrEnum):
    """Lifecycle states of an AV movement mission."""

    CREATED = "CREATED"
    ASSIGNED = "ASSIGNED"
    MOVING = "MOVING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
