DAY ?= 1

.PHONY: install start up seed customers app ask check toy

install:
	uv sync

start:
	docker compose up --build

up:
	docker compose up -d --wait warehouse

seed:
	uv run python db/seed.py

customers:
	uv run python db/add_customers.py

app:
	PYTHONPATH=. uv run uvicorn app.server:app --port 8501 --reload --reload-dir agent --reload-dir app --timeout-graceful-shutdown 1

ask:
	PYTHONPATH=. uv run python -m agent.run_agent "$(Q)"

check:
	PYTHONPATH=. uv run python -m checks.run --day $(DAY)

toy:
	uv run python examples/toy_loop.py
