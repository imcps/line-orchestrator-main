"""Unit tests for the twin state machines."""

import pytest

from app.domain.enums import MissionStatus, VehicleStatus
from app.domain.exceptions import InvalidTransitionError
from app.domain.state_machine import (
    MISSION_TRANSITIONS,
    VEHICLE_TRANSITIONS,
    validate_mission_transition,
    validate_vehicle_transition,
)


class TestVehicleTransitions:
    def test_legal_happy_path(self) -> None:
        validate_vehicle_transition(VehicleStatus.WAITING, VehicleStatus.READY)
        validate_vehicle_transition(VehicleStatus.READY, VehicleStatus.MOVING)
        validate_vehicle_transition(VehicleStatus.MOVING, VehicleStatus.PROCESSING)
        validate_vehicle_transition(VehicleStatus.PROCESSING, VehicleStatus.COMPLETE)

    def test_complete_is_terminal(self) -> None:
        for target in VehicleStatus:
            with pytest.raises(InvalidTransitionError):
                validate_vehicle_transition(VehicleStatus.COMPLETE, target)

    def test_moving_cannot_take_new_mission(self) -> None:
        with pytest.raises(InvalidTransitionError):
            validate_vehicle_transition(VehicleStatus.MOVING, VehicleStatus.READY)

    def test_faulted_recovers_only_to_waiting(self) -> None:
        validate_vehicle_transition(VehicleStatus.FAULTED, VehicleStatus.WAITING)
        with pytest.raises(InvalidTransitionError):
            validate_vehicle_transition(VehicleStatus.FAULTED, VehicleStatus.MOVING)


class TestMissionTransitions:
    def test_legal_happy_path(self) -> None:
        validate_mission_transition(MissionStatus.CREATED, MissionStatus.ASSIGNED)
        validate_mission_transition(MissionStatus.ASSIGNED, MissionStatus.MOVING)
        validate_mission_transition(MissionStatus.MOVING, MissionStatus.COMPLETED)

    def test_terminal_states(self) -> None:
        for terminal in (MissionStatus.COMPLETED, MissionStatus.FAILED):
            for target in MissionStatus:
                with pytest.raises(InvalidTransitionError):
                    validate_mission_transition(terminal, target)

    def test_cannot_skip_assignment(self) -> None:
        with pytest.raises(InvalidTransitionError):
            validate_mission_transition(MissionStatus.CREATED, MissionStatus.MOVING)


def test_transition_tables_cover_every_status() -> None:
    """Adding a new enum member without wiring its transitions must fail
    loudly here, not silently at runtime."""
    assert set(VEHICLE_TRANSITIONS) == set(VehicleStatus)
    assert set(MISSION_TRANSITIONS) == set(MissionStatus)
