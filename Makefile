DAY ?= 1
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)

.PHONY: start stop check ask customers install

start:
	docker compose up --build

stop:
	docker compose down

check:
	docker compose exec app python -m checks.run --day $(DAY)

ask:
	docker compose exec app python -m agent.run_agent "$(Q)"

customers:
	docker compose run --rm -e WAREHOUSE_ADMIN_URL app python db/add_customers.py

install:
	uv sync
