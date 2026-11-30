export HOST_UID := `id -u`
export HOST_GID := `id -g`

# List the commands
default:
    @just --list

# Build the app, load the warehouse once and serve the chat
start:
    docker compose up --build

# Stop everything; the warehouse keeps its data
stop:
    docker compose down

# Add loyalty customers to the database in WAREHOUSE_ADMIN_URL
customers:
    docker compose run --rm -e WAREHOUSE_ADMIN_URL app python db/add_customers.py

# Make a local environment, so your editor knows the packages
install:
    uv sync

# Ask one question from the command line: `just ask "What was ABV in Q3 2026?"`
ask question:
    docker compose exec app python -m agent.run_agent "{{question}}"
