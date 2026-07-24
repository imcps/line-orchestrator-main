"""Tests for MovementService (depart/arrive, no timing involved) and one
thin end-to-end MovementSimulator smoke test (real background thread, very
fast speed factor, bounded wait)."""

import time
from datetime import datetime, timezone
from typing import Tuple

import pytest
import simpy
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.domain.enums import VehicleStatus
from app.domain.exceptions import NotFoundError
from app.integrations.avm import MockAvmClient
from app.integrations.messaging import InMemoryCommandQueue
from app.repositories.bays import BayRepository
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.bay import BayCreate
from app.schemas.mission import MissionCreate
from app.schemas.queue import QueueCreate
from app.schemas.station import StationCreate
from app.schemas.vehicle import VehicleCreate
from app.services.allocation_service import AllocationService
from app.services.bay_service import BayService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.movement_service import MovementService
from app.services.queue_service import QueueService
from app.services.station_service import StationService
from app.services.vehicle_service import VehicleService
from app.simulation.movement_simulator import MovementSimulator


@pytest.fixture()
def event_service(db_session: Session) -> TwinEventService:
    return TwinEventService(EventRepository(db_session))


@pytest.fixture()
def station_service(db_session: Session) -> StationService:
    return StationService(StationRepository(db_session))


@pytest.fixture()
def vehicle_service(
    db_session: Session, event_service: TwinEventService
) -> VehicleService:
    return VehicleService(VehicleRepository(db_session), event_service)


@pytest.fixture()
def bay_service(db_session: Session) -> BayService:
    return BayService(BayRepository(db_session), StationRepository(db_session))


@pytest.fixture()
def queue_service(db_session: Session) -> QueueService:
    return QueueService(QueueRepository(db_session), StationRepository(db_session))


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


@pytest.fixture()
def allocation_service(
    db_session: Session,
    mission_service: MissionService,
    event_service: TwinEventService,
) -> AllocationService:
    return AllocationService(
        BayRepository(db_session),
        QueueRepository(db_session),
        VehicleRepository(db_session),
        mission_service,
        event_service,
    )


@pytest.fixture()
def movement_service(
    db_session: Session,
    allocation_service: AllocationService,
    event_service: TwinEventService,
) -> MovementService:
    return MovementService(
        VehicleRepository(db_session),
        MissionRepository(db_session),
        BayRepository(db_session),
        QueueRepository(db_session),
        allocation_service,
        event_service,
    )


class TestMovementServiceDepart:
    def test_depart_transitions_to_moving(
        self,
        movement_service: MovementService,
        mission_service: MissionService,
        vehicle_service: VehicleService,
        station_service: StationService,
    ) -> None:
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="RIGS"))
        mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        movement_service.depart("CAR001")
        assert vehicle_service.get("CAR001").status == VehicleStatus.MOVING

    def test_depart_unknown_vehicle_raises(
        self, movement_service: MovementService
    ) -> None:
        with pytest.raises(NotFoundError):
            movement_service.depart("GHOST")

    def test_depart_releases_bay_and_drains_queue(
        self,
        movement_service: MovementService,
        allocation_service: AllocationService,
        mission_service: MissionService,
        vehicle_service: VehicleService,
        station_service: StationService,
        bay_service: BayService,
        queue_service: QueueService,
        db_session: Session,
    ) -> None:
        station_service.register(StationCreate(station_name="A"))
        station_service.register(StationCreate(station_name="B"))
        bay_service.register(BayCreate(bay_name="A_01", station_name="A"))
        queue_service.register(
            QueueCreate(queue_name="QA", station_name="A", capacity=5)
        )

        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="A"))
        allocation_service.reserve("CAR001", "A")  # CAR001 occupies A_01

        vehicles = VehicleRepository(db_session)
        vehicle_service.register(VehicleCreate(vin="CAR002", current_location="A"))
        queued = vehicles.get_by_vin("CAR002")
        assert queued is not None
        queued.status = VehicleStatus.WAITING
        queued.queued_at = datetime.now(timezone.utc)
        vehicles.save(queued)
        queue = QueueRepository(db_session).get_by_name("QA")
        assert queue is not None
        queue.current_count = 1
        QueueRepository(db_session).save(queue)

        # CAR001 finishes processing at A and is routed onward to B.
        mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="A", destination="B")
        )
        movement_service.depart("CAR001")

        assert vehicle_service.get("CAR001").status == VehicleStatus.MOVING
        bay = bay_service.get("A_01")
        assert bay.occupied_vehicle_vin == "CAR002"
        assert queue_service.get("QA").current_count == 0
        drained = vehicle_service.get("CAR002")
        assert drained.status == VehicleStatus.READY
        assert drained.destination == "A_01"
        assert drained.queued_at is None


class TestMovementServiceArrive:
    def test_arrive_at_bay_sets_processing(
        self,
        movement_service: MovementService,
        mission_service: MissionService,
        vehicle_service: VehicleService,
        station_service: StationService,
        bay_service: BayService,
    ) -> None:
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="RIGS"))
        mission = mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL_01")
        )
        movement_service.depart("CAR001")

        movement_service.arrive("CAR001", mission.mission_id)

        vehicle = vehicle_service.get("CAR001")
        assert vehicle.status == VehicleStatus.PROCESSING
        assert vehicle.current_location == "VAL"
        assert vehicle.destination is None
        assert vehicle.mission_id is None
        assert vehicle.queued_at is None
        assert mission_service.get(mission.mission_id).status.value == "COMPLETED"

    def test_arrive_at_queue_sets_waiting_and_queued_at(
        self,
        movement_service: MovementService,
        mission_service: MissionService,
        vehicle_service: VehicleService,
        station_service: StationService,
        queue_service: QueueService,
    ) -> None:
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))
        queue_service.register(QueueCreate(queue_name="Q1", station_name="VAL"))
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="RIGS"))
        mission = mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="Q1")
        )
        movement_service.depart("CAR001")

        movement_service.arrive("CAR001", mission.mission_id)

        vehicle = vehicle_service.get("CAR001")
        assert vehicle.status == VehicleStatus.WAITING
        assert vehicle.current_location == "VAL"
        assert vehicle.queued_at is not None

    def test_arrive_at_legacy_station_sets_waiting(
        self,
        movement_service: MovementService,
        mission_service: MissionService,
        vehicle_service: VehicleService,
        station_service: StationService,
    ) -> None:
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="RIGS"))
        mission = mission_service.create(
            MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
        )
        movement_service.depart("CAR001")

        movement_service.arrive("CAR001", mission.mission_id)

        vehicle = vehicle_service.get("CAR001")
        assert vehicle.status == VehicleStatus.WAITING
        assert vehicle.current_location == "VAL"
        assert vehicle.queued_at is None

    def test_arrive_unknown_raises(self, movement_service: MovementService) -> None:
        with pytest.raises(NotFoundError):
            movement_service.arrive("GHOST", "MSN-NOPE")


def _fresh_engine_and_sessionmaker() -> Tuple[object, sessionmaker]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


class TestMovementSimulatorFaultHandling:
    def test_marks_vehicle_faulted_on_unexpected_error(self) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            events = TwinEventService(EventRepository(db))
            stations = StationRepository(db)
            vehicles = VehicleRepository(db)
            bays = BayRepository(db)
            queues = QueueRepository(db)
            missions_repo = MissionRepository(db)
            station_service = StationService(stations)
            vehicle_service = VehicleService(vehicles, events)
            mission_service = MissionService(
                missions_repo, vehicles, stations, MockAvmClient(), events, bays, queues
            )
            station_service.register(StationCreate(station_name="RIGS"))
            station_service.register(StationCreate(station_name="VAL"))
            vehicle_service.register(
                VehicleCreate(vin="CAR001", current_location="RIGS")
            )
            mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL")
            )
            db.commit()
        finally:
            db.close()

        queue = InMemoryCommandQueue()
        simulator = MovementSimulator(queue, session_factory, speed_factor=1000.0)

        # Bogus mission_id: depart() succeeds (CAR001 is a real, READY
        # vehicle), then the mission lookup fails inside _handle_command's
        # try block — a plain (non-realtime) Environment runs this to
        # completion in zero wall-clock time.
        env = simpy.Environment()
        env.process(
            simulator._handle_command(env, {"vin": "CAR001", "mission_id": "MSN-BOGUS"})
        )
        env.run()

        db2 = session_factory()
        try:
            vehicle = VehicleRepository(db2).get_by_vin("CAR001")
            assert vehicle is not None
            assert vehicle.status == VehicleStatus.FAULTED
        finally:
            db2.close()


class TestMovementSimulatorEndToEnd:
    def test_drives_vehicle_from_source_to_destination(self) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            events = TwinEventService(EventRepository(db))
            stations = StationRepository(db)
            vehicles = VehicleRepository(db)
            bays = BayRepository(db)
            queues = QueueRepository(db)
            missions_repo = MissionRepository(db)
            station_service = StationService(stations)
            vehicle_service = VehicleService(vehicles, events)
            bay_service = BayService(bays, stations)
            mission_service = MissionService(
                missions_repo, vehicles, stations, MockAvmClient(), events, bays, queues
            )
            station_service.register(
                StationCreate(station_name="RIGS", x_coordinate=0.0, y_coordinate=0.0)
            )
            station_service.register(
                StationCreate(station_name="VAL", x_coordinate=100.0, y_coordinate=0.0)
            )
            bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
            vehicle_service.register(
                VehicleCreate(vin="CAR001", current_location="RIGS")
            )
            mission = mission_service.create(
                MissionCreate(vehicle_vin="CAR001", source="RIGS", destination="VAL_01")
            )
            db.commit()
            mission_id = mission.mission_id
        finally:
            db.close()

        queue = InMemoryCommandQueue()
        simulator = MovementSimulator(queue, session_factory, speed_factor=500.0)
        simulator.start()
        try:
            queue.send({"vin": "CAR001", "mission_id": mission_id})

            final_status = None
            for _ in range(30):
                time.sleep(0.1)
                db2 = session_factory()
                try:
                    vehicle = VehicleRepository(db2).get_by_vin("CAR001")
                    assert vehicle is not None
                    if vehicle.status in (
                        VehicleStatus.PROCESSING,
                        VehicleStatus.FAULTED,
                    ):
                        final_status = vehicle.status
                        break
                finally:
                    db2.close()
        finally:
            simulator.stop()

        assert final_status == VehicleStatus.PROCESSING
        db3 = session_factory()
        try:
            vehicle = VehicleRepository(db3).get_by_vin("CAR001")
            assert vehicle is not None
            assert vehicle.current_location == "VAL"
            assert vehicle.destination is None
        finally:
            db3.close()


class TestMovementSimulatorDrainRedispatch:
    def test_redispatched_queued_vehicle_is_actually_driven(self) -> None:
        """Regression test: release_and_drain() creates a new mission for
        the drained vehicle from *inside* the simulator's own background
        thread. That mission must enqueue a real movement command
        (SimulatedAvmClient, not MockAvmClient) or the drained vehicle
        would sit at READY forever, never physically driven into the
        freed bay."""
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            events = TwinEventService(EventRepository(db))
            stations = StationRepository(db)
            vehicles = VehicleRepository(db)
            bays = BayRepository(db)
            queues = QueueRepository(db)
            missions_repo = MissionRepository(db)
            station_service = StationService(stations)
            vehicle_service = VehicleService(vehicles, events)
            bay_service = BayService(bays, stations)
            queue_service = QueueService(queues, stations)
            mission_service = MissionService(
                missions_repo, vehicles, stations, MockAvmClient(), events, bays, queues
            )
            allocation = AllocationService(
                bays, queues, vehicles, mission_service, events
            )

            station_service.register(
                StationCreate(station_name="VAL", x_coordinate=100.0, y_coordinate=0.0)
            )
            station_service.register(
                StationCreate(
                    station_name="WATER_TEST", x_coordinate=200.0, y_coordinate=0.0
                )
            )
            bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
            queue_service.register(
                QueueCreate(queue_name="Q_VAL", station_name="VAL", capacity=2)
            )

            vehicle_service.register(
                VehicleCreate(vin="CAR001", current_location="VAL")
            )
            allocation.reserve("CAR001", "VAL")  # occupies VAL_01

            vehicle_service.register(
                VehicleCreate(vin="CAR002", current_location="VAL")
            )
            queued = vehicles.get_by_vin("CAR002")
            assert queued is not None
            queued.status = VehicleStatus.WAITING
            queued.queued_at = datetime.now(timezone.utc)
            vehicles.save(queued)
            q = queues.get_by_name("Q_VAL")
            assert q is not None
            q.current_count = 1
            queues.save(q)

            # CAR001 departs VAL for WATER_TEST — this is what triggers
            # release_and_drain() inside the simulator's own thread.
            mission = mission_service.create(
                MissionCreate(
                    vehicle_vin="CAR001", source="VAL", destination="WATER_TEST"
                )
            )
            db.commit()
            mission_id = mission.mission_id
        finally:
            db.close()

        queue = InMemoryCommandQueue()
        simulator = MovementSimulator(queue, session_factory, speed_factor=500.0)
        simulator.start()
        try:
            queue.send({"vin": "CAR001", "mission_id": mission_id})

            drained_status = None
            for _ in range(40):
                time.sleep(0.1)
                db2 = session_factory()
                try:
                    car2 = VehicleRepository(db2).get_by_vin("CAR002")
                    assert car2 is not None
                    if car2.status in (VehicleStatus.PROCESSING, VehicleStatus.FAULTED):
                        drained_status = car2.status
                        break
                finally:
                    db2.close()
        finally:
            simulator.stop()

        assert drained_status == VehicleStatus.PROCESSING
        db3 = session_factory()
        try:
            car2 = VehicleRepository(db3).get_by_vin("CAR002")
            assert car2 is not None
            assert car2.current_location == "VAL"
            bay = BayRepository(db3).get_by_name("VAL_01")
            assert bay is not None
            assert bay.occupied_vehicle_vin == "CAR002"
        finally:
            db3.close()
