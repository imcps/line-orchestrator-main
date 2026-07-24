"""Seed realistic demo data for stakeholder walkthroughs.

Populates the full production-line flow with stations and a fleet of vehicles
frozen mid-shift across every lifecycle stage (WAITING, READY, MOVING,
PROCESSING, COMPLETE, FAULTED), plus missions in every status the domain
model defines. This is demo-only: it writes vehicle/mission states that
Milestone 1's API cannot produce on its own (no /process-complete yet),
using the ORM directly to preview what the finished flow will look like.

Usage:
    .venv/bin/python -m scripts.seed_demo
"""

from datetime import datetime, timedelta, timezone
from typing import Dict

from app.db.models import (
    BayModel,
    MissionModel,
    QueueModel,
    StationModel,
    VehicleModel,
)
from app.db.session import Base, SessionLocal, engine
from app.domain.enums import BayStatus, MissionStatus, StationStatus, VehicleStatus
from app.domain.flow import PRODUCTION_FLOW

STATION_Y = 0.0
STATION_SPACING = 120.0

# (vin, station index in PRODUCTION_FLOW, vehicle status, offset toward next
#  station as a fraction of STATION_SPACING, mission status or None)
FLEET = [
    ("CAR001", 0, VehicleStatus.WAITING, 0.0, None),
    ("CAR002", 1, VehicleStatus.PROCESSING, 0.0, None),
    ("CAR003", 1, VehicleStatus.READY, 0.0, MissionStatus.CREATED),
    ("CAR004", 2, VehicleStatus.MOVING, 0.5, MissionStatus.MOVING),
    ("CAR005", 3, VehicleStatus.PROCESSING, 0.0, MissionStatus.COMPLETED),
    ("CAR006", 4, VehicleStatus.WAITING, 0.0, None),
    ("CAR007", 5, VehicleStatus.READY, 0.0, MissionStatus.ASSIGNED),
    ("CAR008", 6, VehicleStatus.PROCESSING, 0.0, MissionStatus.COMPLETED),
    ("CAR009", 7, VehicleStatus.COMPLETE, 0.0, MissionStatus.COMPLETED),
    ("CAR010", 2, VehicleStatus.FAULTED, 0.0, MissionStatus.FAILED),
]


def seed() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        stations: Dict[str, StationModel] = {}
        for i, name in enumerate(PRODUCTION_FLOW):
            station = StationModel(
                station_name=name,
                x_coordinate=i * STATION_SPACING,
                y_coordinate=STATION_Y,
                status=StationStatus.ACTIVE,
                capacity=3,
            )
            db.add(station)
            stations[name] = station
        db.flush()

        now = datetime.now(timezone.utc)
        for vin, idx, status, offset, mission_status in FLEET:
            current = PRODUCTION_FLOW[idx]
            nxt = PRODUCTION_FLOW[idx + 1] if idx + 1 < len(PRODUCTION_FLOW) else None
            station = stations[current]

            vehicle = VehicleModel(
                vin=vin,
                current_location=current,
                destination=nxt if mission_status else None,
                status=status,
                x_coordinate=station.x_coordinate + offset * STATION_SPACING,
                y_coordinate=station.y_coordinate,
                speed=8.5 if status == VehicleStatus.MOVING else 0.0,
                heading=0.0,
            )
            db.add(vehicle)
            db.flush()

            if mission_status is not None and nxt is not None:
                mission = MissionModel(
                    mission_id=f"MSN-{vin[-3:]}DEMO",
                    vehicle_vin=vin,
                    source=current,
                    destination=nxt,
                    status=mission_status,
                    created_at=now - timedelta(minutes=15),
                    completed_at=(
                        now - timedelta(minutes=2)
                        if mission_status
                        in (MissionStatus.COMPLETED, MissionStatus.FAILED)
                        else None
                    ),
                )
                db.add(mission)
                vehicle.mission_id = mission.mission_id

        # One vehicle held in a quality/off-flow location, off the main line,
        # to demo that the twin also tracks non-flow locations.
        hold = VehicleModel(
            vin="CAR011",
            current_location="QUALITY_HOLD",
            destination=None,
            status=VehicleStatus.FAULTED,
            x_coordinate=stations["VAL"].x_coordinate,
            y_coordinate=STATION_Y - 80.0,
            speed=0.0,
            heading=0.0,
        )
        db.add(hold)

        # Milestone 3/4 demo: two bays at VAL, one occupied, plus a queue
        # holding a vehicle over bay capacity — demonstrates the Bay
        # Allocation Engine and Queue Engine states side by side.
        val = stations["VAL"]
        bay_occupied = BayModel(
            bay_name="VAL_01", station_name="VAL", status=BayStatus.OCCUPIED
        )
        bay_free = BayModel(
            bay_name="VAL_02", station_name="VAL", status=BayStatus.FREE
        )
        db.add(bay_occupied)
        db.add(bay_free)
        db.flush()

        bay_vehicle = VehicleModel(
            vin="CAR012",
            current_location="VAL",
            status=VehicleStatus.PROCESSING,
            x_coordinate=val.x_coordinate,
            y_coordinate=val.y_coordinate,
        )
        db.add(bay_vehicle)
        db.flush()
        bay_occupied.occupied_vehicle_vin = bay_vehicle.vin

        queue = QueueModel(
            queue_name="Q_VAL", station_name="VAL", capacity=2, current_count=1
        )
        db.add(queue)

        queued_vehicle = VehicleModel(
            vin="CAR013",
            current_location="VAL",
            status=VehicleStatus.WAITING,
            x_coordinate=val.x_coordinate,
            y_coordinate=val.y_coordinate - 40.0,
            queued_at=now - timedelta(minutes=1),
        )
        db.add(queued_vehicle)

        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    print(
        f"Seeded {len(PRODUCTION_FLOW)} stations, {len(FLEET) + 3} vehicles, "
        "2 bays, 1 queue at VAL."
    )


if __name__ == "__main__":
    seed()
