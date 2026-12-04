.PHONY: install lint format typecheck test test-all sample districts process map dashboard run docker

install:
	uv sync
	uv run playwright install chromium

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy src app

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy src app

test:
	uv run pytest -m "not network"

test-all:
	uv run pytest

sample:
	uv run apm sample

districts:
	uv run apm districts

process:
	uv run apm process

map:
	uv run apm map

dashboard:
	uv run apm dashboard

run:
	uv run apm run-all

docker:
	docker compose up --build
