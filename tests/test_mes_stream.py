"""Tests for MesStreamSimulator: the mocked MES event stream that spawns
new vehicles and reports random process completions at a fixed interval."""

from typing import Tuple

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.session import Base
from app.domain.enums import VehicleStatus
from app.domain.flow import PRODUCTION_FLOW
from app.integrations.messaging import InMemoryCommandQueue
from app.repositories.events import EventRepository
from app.repositories.missions import MissionRepository
from app.repositories.stations import StationRepository
from app.repositories.vehicles import VehicleRepository
from app.schemas.station import StationCreate
from app.schemas.vehicle import VehicleCreate
from app.services.events import TwinEventService
from app.services.station_service import StationService
from app.services.vehicle_service import VehicleService
from app.simulation.mes_stream_simulator import MesStreamSimulator


def _fresh_engine_and_sessionmaker() -> Tuple[object, sessionmaker]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(bind=engine, expire_on_commit=False)


class TestMesStreamSimulatorTick:
    def test_noop_when_no_stations_registered(self) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        simulator = MesStreamSimulator(InMemoryCommandQueue(), session_factory)
        simulator.tick()  # must not raise

        db = session_factory()
        try:
            assert VehicleRepository(db).list_all() == []
        finally:
            db.close()

    def test_spawns_vehicle_when_first_station_registered_and_no_candidates(
        self,
    ) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            StationService(StationRepository(db)).register(
                StationCreate(station_name=PRODUCTION_FLOW[0])
            )
            db.commit()
        finally:
            db.close()

        simulator = MesStreamSimulator(InMemoryCommandQueue(), session_factory)
        simulator.tick()

        db2 = session_factory()
        try:
            vehicles = VehicleRepository(db2).list_all()
            assert len(vehicles) == 1
            assert vehicles[0].current_location == PRODUCTION_FLOW[0]
            assert vehicles[0].status == VehicleStatus.WAITING
        finally:
            db2.close()

    def test_reports_process_complete_for_eligible_vehicle(self) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            events = TwinEventService(EventRepository(db))
            stations = StationRepository(db)
            station_service = StationService(stations)
            vehicle_service = VehicleService(VehicleRepository(db), events)
            station_service.register(StationCreate(station_name="RIGS"))
            station_service.register(StationCreate(station_name="VAL"))
            vehicle_service.register(
                VehicleCreate(vin="CAR001", current_location="RIGS")
            )
            db.commit()
        finally:
            db.close()

        simulator = MesStreamSimulator(InMemoryCommandQueue(), session_factory)
        # Force the "report completion" branch deterministically: no first
        # station in this scenario's registered stations happens to be
        # "RIGS" too (PRODUCTION_FLOW[0] == "FA3", unregistered here), so
        # spawning is impossible and the only candidate is CAR001.
        simulator.tick()

        db2 = session_factory()
        try:
            vehicle = VehicleRepository(db2).get_by_vin("CAR001")
            assert vehicle is not None
            assert vehicle.status == VehicleStatus.READY
            assert vehicle.destination == "VAL"
            missions = MissionRepository(db2).list_all()
            assert len(missions) == 1
            assert missions[0].source == "RIGS"
            assert missions[0].destination == "VAL"
        finally:
            db2.close()

    def test_congestion_is_handled_gracefully_and_rolled_back(self) -> None:
        """A DomainError (e.g. twin conflict, congestion) during a tick
        must not crash the loop or leave a half-committed transaction."""
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        db = session_factory()
        try:
            events = TwinEventService(EventRepository(db))
            station_service = StationService(StationRepository(db))
            vehicle_service = VehicleService(VehicleRepository(db), events)
            station_service.register(StationCreate(station_name="RIGS"))
            # No next station registered in the static flow after RIGS in
            # this scenario ("VAL" absent) -> process_complete raises
            # NotFoundError, a DomainError subclass.
            vehicle_service.register(
                VehicleCreate(
                    vin="CAR001",
                    current_location="RIGS",
                    status=VehicleStatus.WAITING,
                )
            )
            db.commit()
        finally:
            db.close()

        simulator = MesStreamSimulator(InMemoryCommandQueue(), session_factory)
        simulator.tick()  # must not raise

        db2 = session_factory()
        try:
            vehicle = VehicleRepository(db2).get_by_vin("CAR001")
            assert vehicle is not None
            # Unaffected: the failed attempt rolled back cleanly.
            assert vehicle.status == VehicleStatus.WAITING
            assert vehicle.destination is None
            assert MissionRepository(db2).list_all() == []
        finally:
            db2.close()


class TestMesStreamSimulatorLifecycle:
    def test_start_and_stop(self) -> None:
        _engine, session_factory = _fresh_engine_and_sessionmaker()
        simulator = MesStreamSimulator(
            InMemoryCommandQueue(), session_factory, interval_seconds=0.05
        )
        simulator.start()
        try:
            pass
        finally:
            simulator.stop()  # must return promptly, not hang
