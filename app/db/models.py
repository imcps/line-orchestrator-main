"""SQLAlchemy ORM models (data layer)."""

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base
from app.domain.enums import BayStatus, MissionStatus, StationStatus, VehicleStatus


def _enum(enum_cls: type) -> SAEnum:
    """Portable enum column: VARCHAR + CHECK constraint everywhere.

    native_enum=False avoids PostgreSQL's CREATE TYPE, which cannot be
    extended inside a transaction and complicates migrations.
    """
    return SAEnum(enum_cls, native_enum=False, length=16)


class VehicleModel(Base):
    """A production vehicle tracked by the Digital Twin."""

    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vin: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    current_location: Mapped[Optional[str]] = mapped_column(String(64))
    destination: Mapped[Optional[str]] = mapped_column(String(64))
    status: Mapped[VehicleStatus] = mapped_column(
        _enum(VehicleStatus), default=VehicleStatus.WAITING
    )
    x_coordinate: Mapped[float] = mapped_column(Float, default=0.0)
    y_coordinate: Mapped[float] = mapped_column(Float, default=0.0)
    speed: Mapped[float] = mapped_column(Float, default=0.0)
    heading: Mapped[float] = mapped_column(Float, default=0.0)
    mission_id: Mapped[Optional[str]] = mapped_column(String(32))
    # Set on arrival at a queue, cleared on redispatch to a freed bay — the
    # FIFO ordering key for AllocationService.release_and_drain.
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    # Optimistic lock: concurrent stale updates raise StaleDataError (=> 409)
    # instead of silently overwriting twin state.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": version}


class StationModel(Base):
    """A process station on the production line."""

    __tablename__ = "stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    x_coordinate: Mapped[float] = mapped_column(Float, default=0.0)
    y_coordinate: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[StationStatus] = mapped_column(
        _enum(StationStatus), default=StationStatus.ACTIVE
    )
    capacity: Mapped[int] = mapped_column(Integer, default=1)


class BayModel(Base):
    """A single processing bay belonging to a station (e.g. VAL_01)."""

    __tablename__ = "bays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bay_name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    station_name: Mapped[str] = mapped_column(
        String(64), ForeignKey("stations.station_name"), index=True
    )
    status: Mapped[BayStatus] = mapped_column(_enum(BayStatus), default=BayStatus.FREE)
    occupied_vehicle_vin: Mapped[Optional[str]] = mapped_column(
        String(32), ForeignKey("vehicles.vin")
    )


class QueueModel(Base):
    """A waiting area serving one station (e.g. Q1 for VAL).

    One queue per station in v1 — station_name is unique, matching
    CLAUDE.md's Q1/Q2/Q3-per-congested-location framing.
    """

    __tablename__ = "queues"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    queue_name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    station_name: Mapped[str] = mapped_column(
        String(64), ForeignKey("stations.station_name"), unique=True, index=True
    )
    capacity: Mapped[int] = mapped_column(Integer, default=1)
    current_count: Mapped[int] = mapped_column(Integer, default=0)


class MissionModel(Base):
    """An AV movement request handed to the AVM vendor."""

    __tablename__ = "missions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mission_id: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    vehicle_vin: Mapped[str] = mapped_column(
        String(32), ForeignKey("vehicles.vin"), index=True
    )
    source: Mapped[str] = mapped_column(String(64))
    destination: Mapped[str] = mapped_column(String(64))
    status: Mapped[MissionStatus] = mapped_column(
        _enum(MissionStatus), default=MissionStatus.CREATED
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class TwinEventModel(Base):
    """Append-only audit trail of every twin state change.

    Serves debugging ("why does the twin think this?"), feeds the future
    KPI engine, and is the outbox source when EventBridge publishing lands.
    """

    __tablename__ = "twin_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)
    )
    entity_type: Mapped[str] = mapped_column(String(16), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    detail: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON)
