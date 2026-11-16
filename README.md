# Retail agent: bootcamp starter

The app you build over the ten days of the Ycotek bootcamp's AI module: a chat that answers
questions about the retail warehouse in plain English.

```bash
cp .env.example .env     # add your Anthropic API key
make install             # uv sync
make up                  # Postgres on localhost:5544
make seed                # load the seeded copy of the Gold layer (a minute or two)
make app                 # the chat UI at http://localhost:8501
make check DAY=1         # the day's check; DAY=all runs days 3 to 9
```

## What is already here

- `app/` is the chat UI. Don't edit it. It calls `answer()` and draws whatever fields of the
  returned `Answer` (`app/contract.py`) are filled.
- `agent/answer.py` is where you start. It yields one `Answer` and does nothing else yet.
- `docs/` describes the warehouse for the agent: tables, metric definitions and query rules.
- `db/seed.py` builds a seeded copy of the Gold layer, for days 1–2 and as a fallback later.
- `db/add_customers.py` adds loyalty customers to your own Gold layer for day 6
  (`WAREHOUSE_ADMIN_URL=… make customers`).
- `checks/` holds each day's check questions and the checker behind `make check`.
- `playground/` is a small file with bugs, for day 1.
- `examples/toy_loop.py` is the agent loop with a pretend model (`make toy`).

Each day's finished result lives on the `day-NN` branch, published after that day's check.
