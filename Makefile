DAY ?= 1

.PHONY: install up seed customers app check toy

install:
	uv sync

up:
	docker compose up -d --wait

seed:
	uv run python db/seed.py

customers:
	uv run python db/add_customers.py

app:
	PYTHONPATH=. uv run uvicorn app.server:app --port 8501 --reload --reload-dir agent --reload-dir app --timeout-graceful-shutdown 1

check:
	PYTHONPATH=. uv run python -m checks.run --day $(DAY)

toy:
	uv run python examples/toy_loop.py
