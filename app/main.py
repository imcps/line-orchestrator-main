"""Application factory for the Line Orchestrator & Digital Twin API."""

import logging
from contextlib import asynccontextmanager
from typing import AsyncContextManager, AsyncGenerator, Callable, Dict, Optional

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app.api.routes import bays, events, missions, process, queues, stations, vehicles
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.domain.exceptions import (
    DuplicateError,
    InvalidOperationError,
    NotFoundError,
)
from app.integrations.messaging import InMemoryCommandQueue
from app.simulation.mes_stream_simulator import MesStreamSimulator
from app.simulation.movement_simulator import MovementSimulator


def _make_lifespan(
    sim_enabled: bool,
    speed_factor: float,
    mes_stream_enabled: bool,
    mes_stream_interval: float,
) -> Callable[[FastAPI], AsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        movement_simulator: Optional[MovementSimulator] = None
        mes_stream: Optional[MesStreamSimulator] = None
        if sim_enabled:
            movement_simulator = MovementSimulator(
                app.state.command_queue, SessionLocal, speed_factor=speed_factor
            )
            movement_simulator.start()
            app.state.movement_simulator = movement_simulator
        if mes_stream_enabled:
            mes_stream = MesStreamSimulator(
                app.state.command_queue,
                SessionLocal,
                interval_seconds=mes_stream_interval,
            )
            mes_stream.start()
            app.state.mes_stream_simulator = mes_stream
        yield
        if movement_simulator is not None:
            movement_simulator.stop()
        if mes_stream is not None:
            mes_stream.stop()

    return lifespan


def create_app(
    enable_simulator: Optional[bool] = None, enable_mes_stream: Optional[bool] = None
) -> FastAPI:
    """Build the FastAPI app with routes and domain-error mapping.

    Schema is owned by Alembic (`alembic upgrade head`), not the app.

    enable_simulator/enable_mes_stream override ORCH_SIM_ENABLED/
    ORCH_MES_STREAM_ENABLED — tests pass False for both so no HTTP-level
    test ever depends on real wall-clock timing or background-generated
    data.
    """
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    simulator_enabled = (
        settings.sim_enabled if enable_simulator is None else enable_simulator
    )
    mes_stream_enabled = (
        settings.mes_stream_enabled if enable_mes_stream is None else enable_mes_stream
    )

    app = FastAPI(
        title=settings.app_name,
        lifespan=_make_lifespan(
            simulator_enabled,
            settings.sim_speed_factor,
            mes_stream_enabled,
            settings.mes_stream_interval_seconds,
        ),
    )
    # Single shared mock-SQS queue for this app instance: the producer is a
    # request thread (SimulatedAvmClient.send_mission), the consumer is the
    # MovementSimulator's background thread. Per-app-instance (not a module
    # global) preserves test isolation across create_app() calls.
    app.state.command_queue = InMemoryCommandQueue()

    app.include_router(vehicles.router)
    app.include_router(stations.router)
    app.include_router(bays.router)
    app.include_router(queues.router)
    app.include_router(missions.router)
    app.include_router(process.router)
    app.include_router(events.router)

    def _handler(status_code: int, message: Optional[str] = None):
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return JSONResponse(
                status_code=status_code,
                content={"detail": message or str(exc)},
            )

        return handle

    app.add_exception_handler(NotFoundError, _handler(status.HTTP_404_NOT_FOUND))
    app.add_exception_handler(DuplicateError, _handler(status.HTTP_409_CONFLICT))
    app.add_exception_handler(
        InvalidOperationError, _handler(status.HTTP_422_UNPROCESSABLE_ENTITY)
    )
    # Optimistic lock violation: another writer updated the row first.
    app.add_exception_handler(
        StaleDataError,
        _handler(
            status.HTTP_409_CONFLICT,
            "Concurrent modification detected; retry the request",
        ),
    )

    @app.get("/health", tags=["ops"])
    def health() -> Dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
