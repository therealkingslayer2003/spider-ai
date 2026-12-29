"""Start the terminal interface: ``uv run python -m app.cli``."""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.cli.app import Session, SpiderApp
from app.cli.research import LocalResearch
from app.cli.trust import TrustedFolders
from app.core.config import get_settings
from app.core.logging import configure_file_logging

# The same file the settings are read from.
_ENV_FILE = Path(".env")
_AFTER_SETUP = "--after-setup"


def main() -> None:
    load_dotenv(_ENV_FILE)
    settings = get_settings()
    configure_file_logging(settings.spider_ai_cli_log_path)
    session = Session(
        env_file=_ENV_FILE,
        # The launcher moves to the project folder and passes on where it was called.
        folder=Path(os.environ.get("SPIDER_AI_FOLDER") or Path.cwd()),
        trusted=TrustedFolders(settings.spider_ai_trust_path),
        snapshot_model=settings.snapshot_model,
        filings_model=settings.sec_analyst_answer_model,
    )
    welcome = (
        "Saved, and restarted with your keys." if _AFTER_SETUP in sys.argv else None
    )
    saved = SpiderApp(LocalResearch(_ENV_FILE), session, welcome=welcome).run()
    if saved:
        restart(saved)


def restart(saved: dict[str, str]) -> None:
    """Start over in a new process, because settings and services are cached."""
    # The old values were loaded into the environment, which wins over .env.
    os.environ.update(saved)
    os.execv(sys.executable, [sys.executable, "-m", "app.cli", _AFTER_SETUP])


if __name__ == "__main__":
    main()
