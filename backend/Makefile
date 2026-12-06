.PHONY: help install format lint type test check run migrate

help:
	@echo "Targets: install format lint type test check run migrate"

install:
	uv sync --dev

format:
	uv run ruff format .

lint:
	uv run ruff check .

type:
	uv run mypy

test:
	uv run coverage run -m pytest
	uv run coverage report

check: lint type test

run:
	uv run uvicorn app.main:app --reload

migrate:
	uv run alembic upgrade head
