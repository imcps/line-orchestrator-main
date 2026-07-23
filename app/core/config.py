"""Application configuration via environment variables (ORCH_* prefix)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings.

    database_url defaults to a local SQLite file for development; point it at
    PostgreSQL RDS in deployed environments, e.g.
    ORCH_DATABASE_URL=postgresql+psycopg2://user:pass@host/orchestrator
    """

    model_config = SettingsConfigDict(env_prefix="ORCH_")

    app_name: str = "Line Orchestrator & Digital Twin"
    database_url: str = "sqlite:///./orchestrator.db"
    log_level: str = "INFO"

    # Digital Twin movement simulation (SimPy-driven MovementSimulator).
    sim_enabled: bool = True
    # Real-time divisor: 1.0 = real time, 10.0 = 10x faster demo playback.
    sim_speed_factor: float = 1.0

    # Mocked MES event stream (MesStreamSimulator): periodically reports
    # random process completions / new vehicles entering the line, so the
    # twin stays alive without manual API calls.
    mes_stream_enabled: bool = True
    mes_stream_interval_seconds: float = 5.0


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()
