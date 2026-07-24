"""Unit tests for Milestone 3 (Bay Allocation Engine) and Milestone 4
(Queue Engine): BayService, QueueService, AllocationService."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.domain.enums import BayStatus, VehicleStatus
from app.domain.exceptions import DuplicateError, InvalidOperationError, NotFoundError
from app.integrations.avm import MockAvmClient
from app.repositories.bays import BayRepository
from app.repositories.missions import MissionRepository
from app.repositories.queues import QueueRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.bay import BayCreate
from app.schemas.queue import QueueCreate
from app.schemas.station import StationCreate
from app.schemas.vehicle import VehicleCreate
from app.services.allocation_service import AllocationService
from app.services.bay_service import BayService
from app.services.events import TwinEventService
from app.services.mission_service import MissionService
from app.services.queue_service import QueueService
from app.services.station_service import StationService
from app.services.vehicle_service import VehicleService


@pytest.fixture()
def event_service(db_session: Session) -> TwinEventService:
    from app.repositories.events import EventRepository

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


class TestBayService:
    def test_register_and_list(
        self, bay_service: BayService, station_service: StationService
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_02", station_name="VAL"))
        names = {b.bay_name for b in bay_service.list_all()}
        assert names == {"VAL_01", "VAL_02"}
        assert bay_service.get("VAL_01").status == BayStatus.FREE

    def test_duplicate_name_rejected(
        self, bay_service: BayService, station_service: StationService
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        with pytest.raises(DuplicateError):
            bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))

    def test_unknown_station_rejected(self, bay_service: BayService) -> None:
        with pytest.raises(NotFoundError):
            bay_service.register(BayCreate(bay_name="VAL_01", station_name="MARS"))

    def test_get_missing_raises(self, bay_service: BayService) -> None:
        with pytest.raises(NotFoundError):
            bay_service.get("NOPE")


class TestQueueService:
    def test_register_and_list(
        self, queue_service: QueueService, station_service: StationService
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        queue_service.register(
            QueueCreate(queue_name="Q1", station_name="VAL", capacity=3)
        )
        queue = queue_service.get("Q1")
        assert queue.capacity == 3
        assert queue.current_count == 0

    def test_duplicate_name_rejected(
        self, queue_service: QueueService, station_service: StationService
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        queue_service.register(QueueCreate(queue_name="Q1", station_name="VAL"))
        with pytest.raises(DuplicateError):
            queue_service.register(QueueCreate(queue_name="Q1", station_name="VAL"))

    def test_duplicate_station_rejected(
        self, queue_service: QueueService, station_service: StationService
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        queue_service.register(QueueCreate(queue_name="Q1", station_name="VAL"))
        with pytest.raises(DuplicateError):
            queue_service.register(QueueCreate(queue_name="Q2", station_name="VAL"))

    def test_unknown_station_rejected(self, queue_service: QueueService) -> None:
        with pytest.raises(NotFoundError):
            queue_service.register(QueueCreate(queue_name="Q1", station_name="MARS"))


class TestAllocationServiceReserve:
    @pytest.fixture(autouse=True)
    def _setup(self, station_service: StationService) -> None:
        station_service.register(StationCreate(station_name="RIGS"))
        station_service.register(StationCreate(station_name="VAL"))

    def test_passthrough_when_station_unmanaged(
        self, allocation_service: AllocationService
    ) -> None:
        result = allocation_service.reserve("CAR001", "VAL")
        assert result.kind == "none"
        assert result.target is None

    def test_picks_free_bay(
        self, allocation_service: AllocationService, bay_service: BayService
    ) -> None:
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        result = allocation_service.reserve("CAR001", "VAL")
        assert result.kind == "bay"
        assert result.target == "VAL_01"
        assert bay_service.get("VAL_01").status == BayStatus.OCCUPIED
        assert bay_service.get("VAL_01").occupied_vehicle_vin == "CAR001"

    def test_two_vehicles_get_different_bays(
        self, allocation_service: AllocationService, bay_service: BayService
    ) -> None:
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_02", station_name="VAL"))
        first = allocation_service.reserve("CAR001", "VAL")
        second = allocation_service.reserve("CAR002", "VAL")
        assert first.target != second.target
        assert {first.target, second.target} == {"VAL_01", "VAL_02"}

    def test_falls_back_to_queue_when_bays_full(
        self,
        allocation_service: AllocationService,
        bay_service: BayService,
        queue_service: QueueService,
    ) -> None:
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        queue_service.register(
            QueueCreate(queue_name="Q1", station_name="VAL", capacity=2)
        )
        allocation_service.reserve("CAR001", "VAL")  # takes the only bay
        result = allocation_service.reserve("CAR002", "VAL")
        assert result.kind == "queue"
        assert result.target == "Q1"
        assert queue_service.get("Q1").current_count == 1

    def test_raises_congestion_when_bay_and_queue_full(
        self,
        allocation_service: AllocationService,
        bay_service: BayService,
        queue_service: QueueService,
    ) -> None:
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        queue_service.register(
            QueueCreate(queue_name="Q1", station_name="VAL", capacity=1)
        )
        allocation_service.reserve("CAR001", "VAL")  # takes the bay
        allocation_service.reserve("CAR002", "VAL")  # takes the only queue slot
        with pytest.raises(InvalidOperationError):
            allocation_service.reserve("CAR003", "VAL")


class TestAllocationServiceReleaseAndDrain:
    @pytest.fixture(autouse=True)
    def _setup(
        self,
        station_service: StationService,
        bay_service: BayService,
        queue_service: QueueService,
    ) -> None:
        station_service.register(StationCreate(station_name="VAL"))
        bay_service.register(BayCreate(bay_name="VAL_01", station_name="VAL"))
        queue_service.register(
            QueueCreate(queue_name="Q1", station_name="VAL", capacity=5)
        )

    def _queue_vehicle_at(
        self,
        vehicle_service: VehicleService,
        vehicles: VehicleRepository,
        vin: str,
        queued_at: datetime,
    ) -> None:
        """Simulates a vehicle that has already physically arrived and is
        holding in the VAL queue (what MovementService.arrive() would have
        set) without going through the full movement flow."""
        vehicle_service.register(VehicleCreate(vin=vin, current_location="VAL"))
        vehicle = vehicles.get_by_vin(vin)
        assert vehicle is not None
        vehicle.status = VehicleStatus.WAITING
        vehicle.queued_at = queued_at
        vehicles.save(vehicle)

    def test_noop_when_vehicle_occupies_no_bay(
        self, allocation_service: AllocationService
    ) -> None:
        allocation_service.release_and_drain("GHOST")  # must not raise

    def test_frees_bay_with_empty_queue(
        self,
        allocation_service: AllocationService,
        bay_service: BayService,
        vehicle_service: VehicleService,
    ) -> None:
        # Physically at VAL (occupying the bay it's about to depart) —
        # release_and_drain only frees a bay that matches current_location.
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="VAL"))
        allocation_service.reserve("CAR001", "VAL")
        allocation_service.release_and_drain("CAR001")
        bay = bay_service.get("VAL_01")
        assert bay.status == BayStatus.FREE
        assert bay.occupied_vehicle_vin is None

    def test_drains_oldest_waiter_into_freed_bay(
        self,
        allocation_service: AllocationService,
        bay_service: BayService,
        queue_service: QueueService,
        vehicle_service: VehicleService,
        db_session: Session,
    ) -> None:
        vehicles = VehicleRepository(db_session)
        vehicle_service.register(VehicleCreate(vin="CAR001", current_location="VAL"))
        allocation_service.reserve("CAR001", "VAL")  # occupies VAL_01
        now = datetime.now(timezone.utc)
        self._queue_vehicle_at(
            vehicle_service, vehicles, "CAR002", now - timedelta(seconds=10)
        )
        self._queue_vehicle_at(
            vehicle_service, vehicles, "CAR003", now - timedelta(seconds=5)
        )
        queue_service.get("Q1")  # sanity: registered
        queue = QueueRepository(db_session).get_by_name("Q1")
        assert queue is not None
        queue.current_count = 2
        QueueRepository(db_session).save(queue)

        allocation_service.release_and_drain("CAR001")

        bay = bay_service.get("VAL_01")
        assert bay.occupied_vehicle_vin == "CAR002"  # the earlier waiter, not CAR003
        assert bay.status == BayStatus.OCCUPIED
        assert queue_service.get("Q1").current_count == 1
        drained = vehicle_service.get("CAR002")
        assert drained.queued_at is None
        assert drained.status == VehicleStatus.READY
        assert drained.destination == "VAL_01"
