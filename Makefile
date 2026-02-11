.PHONY: install dev lint type-check test test-unit test-integration format clean localstack-up localstack-down

install:
	uv pip install -e .

dev:
	uv pip install -e ".[dev]"

lint:
	ruff check src/ tests/

format:
	ruff check --fix src/ tests/
	ruff format src/ tests/

type-check:
	mypy src/cloud_benchmark/

test:
	pytest

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

localstack-up:
	docker compose -f docker/docker-compose.yml up -d

localstack-down:
	docker compose -f docker/docker-compose.yml down

clean:
	rm -rf dist/ build/ *.egg-info .pytest_cache .mypy_cache htmlcov/
	find . -type d -name __pycache__ -exec rm -rf {} +
