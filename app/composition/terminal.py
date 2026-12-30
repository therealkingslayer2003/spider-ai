"""What the terminal interface needs, in one module it can import late."""

from app.composition.sec_analyst import get_sec_analyst, get_sec_answer_writer
from app.composition.shared import get_database
from app.composition.snapshot import (
    build_asset_snapshot_service,
    get_snapshot_artifact_persistence_service,
)
from app.core.config import get_settings

__all__ = [
    "build_asset_snapshot_service",
    "get_database",
    "get_sec_analyst",
    "reload_models",
]


def reload_models() -> None:
    """Read the settings again and rebuild what holds a snapshot or answer model."""
    get_settings.cache_clear()
    get_snapshot_artifact_persistence_service.cache_clear()
    get_sec_answer_writer.cache_clear()
    get_sec_analyst.cache_clear()
