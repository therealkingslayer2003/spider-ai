import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rich.logging import RichHandler

from app.core.config import get_settings


def configure_logging() -> None:
    settings = get_settings()

    level = logging.DEBUG if settings.app_debug else logging.INFO
    handler: logging.Handler

    if settings.app_pretty_logs:
        handler = RichHandler(
            rich_tracebacks=True,
            show_path=False,
            markup=False,
        )
        log_format = "%(message)s"
    else:
        handler = logging.StreamHandler(sys.stdout)
        log_format = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

    logging.basicConfig(
        level=level,
        format=log_format,
        handlers=[handler],
        force=True,
    )

    _quiet_http_loggers()


def configure_file_logging(path: Path) -> None:
    """Log to a file only, for an interface that owns the terminal screen."""
    path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        handlers=[
            RotatingFileHandler(
                path, maxBytes=2_000_000, backupCount=1, encoding="utf-8"
            )
        ],
        force=True,
    )
    _quiet_http_loggers()


def _quiet_http_loggers() -> None:
    for noisy_logger in ("httpx", "httpcore"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)
