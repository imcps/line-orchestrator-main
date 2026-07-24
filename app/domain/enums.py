"""Domain enumerations for the line orchestration platform."""

# StrEnum is Python 3.11+; str+Enum mixin is the standard pre-3.11 backport
# and behaves identically here since every call site uses .value explicitly
# rather than relying on str(member) (Python 3.8 target).
from enum import Enum


class VehicleStatus(str, Enum):
    """Lifecycle states of a production vehicle on the line."""

    WAITING = "WAITING"
    READY = "READY"
    MOVING = "MOVING"
    PROCESSING = "PROCESSING"
    COMPLETE = "COMPLETE"
    FAULTED = "FAULTED"


class StationStatus(str, Enum):
    """Operational states of a process station."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    FAULTED = "FAULTED"


class BayStatus(str, Enum):
    """Occupancy state of a single processing bay.

    A simple flip owned by AllocationService, not a multi-step workflow —
    deliberately has no transition table in state_machine.py.
    """

    FREE = "FREE"
    OCCUPIED = "OCCUPIED"
    OUT_OF_SERVICE = "OUT_OF_SERVICE"


class MissionStatus(str, Enum):
    """Lifecycle states of an AV movement mission."""

    CREATED = "CREATED"
    ASSIGNED = "ASSIGNED"
    MOVING = "MOVING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
