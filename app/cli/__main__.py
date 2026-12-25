"""Start the terminal interface: ``uv run python -m app.cli``."""

from dotenv import load_dotenv

from app.cli.app import SpiderApp
from app.cli.research import LocalResearch
from app.core.config import get_settings
from app.core.logging import configure_file_logging


def main() -> None:
    load_dotenv()
    configure_file_logging(get_settings().spider_ai_cli_log_path)
    SpiderApp(LocalResearch()).run()


if __name__ == "__main__":
    main()
