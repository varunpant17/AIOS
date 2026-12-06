# Contributing to AIOS

Thanks for contributing! This guide covers the local development workflow and
the quality gates enforced in CI.

## Prerequisites

- Python 3.12 (`backend/.python-version` pins it)
- [uv](https://docs.astral.sh/uv/) package manager
- A reachable PostgreSQL instance for running the API

## Setup

```sh
cd backend
cp .env.example .env          # then set DATABASE_URL and a local SECRET_KEY
uv sync --dev                 # install runtime + dev dependencies
uv run pre-commit install     # enable git hooks (from repo root config)
```

> **Note:** the dev dependency group was added to `pyproject.toml`. Run
> `uv lock` once and commit the refreshed `uv.lock` so the frozen Docker build
> (`uv sync --frozen`) stays reproducible.

## Everyday commands

Run these from `backend/` (a `Makefile` provides shortcuts):

```sh
make format     # uv run ruff format .
make lint       # uv run ruff check .
make type       # uv run mypy
make test       # uv run coverage run -m pytest && uv run coverage report
make check      # lint + type + test
```

Or run the underlying tools directly with `uv run <tool>`.

## Quality gates

Every pull request must pass CI (`.github/workflows/ci.yml`):

1. **Ruff** lint (`ruff check`) and format check (`ruff format --check`)
2. **mypy** type checking on `app/`
3. **pytest** with coverage
4. **gitleaks** secret scan

Fix issues locally with `make format` and `make lint` before pushing.

## Database migrations

After changing SQLAlchemy models:

```sh
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

Review generated migrations before committing. Migrations are applied as an
operator-controlled step, never at application startup.

## Commit style

Follow Conventional Commits: `type(scope): imperative summary`
(e.g. `feat(auth): add refresh token rotation`).

## Security

Never commit secrets or `.env` files. Report vulnerabilities per
[SECURITY.md](./SECURITY.md).
