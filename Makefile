.PHONY: cli install-cli format format-check lint test clean help

help:
	@echo "Available commands:"
	@echo "  make cli          - Start the terminal interface"
	@echo "  make install-cli  - Add the spider-ai command, next to uv"
	@echo "  make format       - Format code with ruff"
	@echo "  make format-check - Check code formatting without changes"
	@echo "  make lint         - Lint code with ruff and check the import rules"
	@echo "  make test         - Run pytest"
	@echo "  make clean        - Remove build artifacts"

cli:
	./scripts/spider-ai

# The folder uv is in is on PATH. An existing file there is never replaced.
install-cli:
	ln -s "$(CURDIR)/scripts/spider-ai" "$(dir $(shell command -v uv))spider-ai"

format:
	uv run ruff format app/ tests/

format-check:
	uv run ruff format --check app/ tests/

lint:
	uv run ruff check app/ evals/ tests/
	uv run lint-imports

lint-fix:
	uv run ruff check --fix app/ evals/ tests/

test:
	uv run pytest

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .ruff_cache .mypy_cache build/ dist/ *.egg-info/
