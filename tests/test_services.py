"""Unit tests for the service layer (no HTTP involved)."""

import pytest
from sqlalchemy.orm import Session

from app.domain.enums import MissionStatus, VehicleStatus
from app.domain.exceptions import (
    DuplicateError,
    InvalidOperationError,
    InvalidTransitionError,
    NotFoundError,
)
from app.integrations.avm import MockAvmClient
from app.repositories.bays import BayRepository
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.mission import MissionCreate
from app.schemas.station import StationCreate
from app.schemas.vehicle import VehicleCreate
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.station_service import StationService
from app.services.vehicle_service import VehicleService


@pytest.fixture()
def event_service(db_session: Session) -> TwinEventService:
    return TwinEventService(EventRepository(db_session))


@pytest.fixture()
def vehicle_service(
    db_session: Session, event_service: TwinEventService
) -> VehicleService:
    return VehicleService(VehicleRepository(db_session), event_service)


@pytest.fixture()
def station_service(db_session: Session) -> StationService:
    return StationService(StationRepository(db_session))


@pytest.fixture()
def mission_service(
    db_session: Session, event_service: TwinEventService
) -> MissionService:
    return MissionService(
        MissionRepository(db_session),
        VehicleRepository(db_session),
        StationRepository(db_session),
        MockAvmClient(),
        event_service,
        BayRepository(db_session),
        QueueRepository(db_session),
    )


class TestVehicleService:
    def test_register_and_get(self, vehicle_service: VehicleService) -> None:
        created = vehicle_service.register(
            VehicleCreate(vin="CAR001", current_location="FA3")
        )
        assert created.vin == "CAR001"
        assert created.status == VehicleStatus.WAITING
        assert created.version == 1
        assert vehicle_service.get("CAR001").id == created.id

    def test_register_records_event(
        self, vehicle_service: VehicleService, event_service: TwinEventService
    ) -> None:
        vehicle_service.register(VehicleCreate(vin="CAR001"))
        events = event_service.history(entity_id="CAR001")
        assert [e.event_type for e in events] == ["VEHICLE_REGISTERED"]

    def test_duplicate_vin_rejected(self, vehicle_service: VehicleService) -> None:
        vehicle_service.register(VehicleCreate(vin="CAR001"))
        with pytest.raises(DuplicateError):
            vehicle_service.register(VehicleCreate(vin="CAR001"))

    def test_get_missing_raises(self, vehicle_service: VehicleService) -> None:
        with pytest.raises(NotFoundError):
            vehicle_service.get("NOPE")


class TestStationService:
    def test_register_and_list(self, station_service: StationService) -> None:
        station_service.register(StationCreate(station_name="RIGS", capacity=4))
        station_service.register(StationCreate(station_name="VAL", capacity=3))
        names = {s.station_name for s in station_service.list_all()}
        assert names == {"RIGS", "VAL"}

    def test_duplicate_name_rejected(self, station_service: StationService) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        with pytest.raises(DuplicateError):
            station_service.register(StationCreate(station_name="VAL"))


class TestMissionService:
    @pytest.fixture(autouse=True)
    def _setup(
        self,
        vehicle_service: VehicleService,
        station_service: StationService,
    ) -> None:
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="RIGS"))
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))

    def test_create_mission_updates_twin(
        self,
        mission_service: MissionService,
        vehicle_service: VehicleService,
    ) -> None:
        mission = mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        # mock AVM accepts instantly, so the mission lands ASSIGNED
        assert mission.status == MissionStatus.ASSIGNED
        assert mission.mission_id.startswith("MSN-")

        vehicle = vehicle_service.get("CAR001")
        assert vehicle.destination == "VAL"
        assert vehicle.mission_id == mission.mission_id
        assert vehicle.status == VehicleStatus.READY

    def test_optimistic_lock_version_increments(
        self,
        mission_service: MissionService,
        vehicle_service: VehicleService,
    ) -> None:
        assert vehicle_service.get("CAR001").version == 1
        mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        assert vehicle_service.get("CAR001").version == 2

    def test_create_records_events(
        self,
        mission_service: MissionService,
        event_service: TwinEventService,
    ) -> None:
        mission = mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        types = {e.event_type for e in event_service.history(entity_id="CAR001")}
        assert "STATUS_CHANGED" in types
        mission_events = event_service.history(entity_id=mission.mission_id)
        assert [e.event_type for e in mission_events] == ["MISSION_CREATED"]

    def test_vehicle_in_illegal_state_rejected(
        self,
        mission_service: MissionService,
        vehicle_service: VehicleService,
    ) -> None:
        # A vehicle already READY (has a mission) cannot take another one.
        mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        with pytest.raises(InvalidTransitionError):
            mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
            )

    def test_unknown_vehicle_rejected(self, mission_service: MissionService) -> None:
        with pytest.raises(NotFoundError):
            mission_service.create(
                MissionCreate(vehicle_vin="GHOST", source="RIGS", destination="VAL")
            )

    def test_unknown_station_rejected(self, mission_service: MissionService) -> None:
        with pytest.raises(NotFoundError):
            mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="MARS")
            )

    def test_same_source_destination_rejected(
        self, mission_service: MissionService
    ) -> None:
        with pytest.raises(InvalidOperationError):
            mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="VAL", destination="VAL")
            )

    def test_create_is_atomic_when_twin_update_fails(
        self,
        mission_service: MissionService,
        db_session: Session,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """If the vehicle twin update fails, the mission must not survive.

        Guards the unit-of-work boundary: repositories only flush, so a
        rollback at the request boundary discards the whole operation.
        With repository-level commits this test fails (orphan mission).
        """

        def boom(vehicle: object) -> None:
            raise RuntimeError("simulated twin update failure")

        monkeypatch.setattr(mission_service._vehicles, "save", boom)
        with pytest.raises(RuntimeError):
            mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
            )
        db_session.rollback()  # what get_db does on exception
        assert mission_service.list_all() == []


class TestConcurrencySafety:
    def test_duplicate_vin_race_maps_to_domain_error(
        self,
        vehicle_service: VehicleService,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A concurrent insert between existence-check and flush must
        surface as DuplicateError (409), not an unhandled IntegrityError
        (500). Simulated by blinding the pre-check."""
        vehicle_service.register(VehicleCreate(vin="CAR001"))
        monkeypatch.setattr(vehicle_service._vehicles, "get_by_vin", lambda vin: None)
        with pytest.raises(DuplicateError):
            vehicle_service.register(VehicleCreate(vin="CAR001"))
