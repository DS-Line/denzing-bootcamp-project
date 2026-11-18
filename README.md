# Retail agent

A chat that answers managers' questions about a retail chain's sales in plain English. Claude finds
the tables it needs, writes and runs read-only SQL on the warehouse, and answers from the rows.
Questions are guarded on the way in, every query is checked before it runs, and customers' personal
data is masked before Claude sees it.

## Start it

You need Docker, [just](https://just.systems/man/en/packages.html) and an Anthropic API key.

```bash
cp .env.example .env     # add your Anthropic API key
just start               # builds the app, loads the warehouse once, serves the chat
```

Then open http://localhost:8501. The first start builds the image and loads the seeded warehouse,
which takes a few minutes; later starts take seconds. `just stop` stops everything; the warehouse
keeps its data.

## Check it

With `just start` running:

```bash
just check all           # asks the check questions for days 3 to 9 and prints the score
just ask "What was ABV in Q3 2026?"
```

The checks compare each answer with reference SQL run on the same database, so they pass on your own
Gold layer as well as on the seeded copy.

## How it is put together

- `agent/run_agent.py` is the one way in. The chat, the checks and `just ask` all go through it, so
  no path skips a guard or the mask.
- `agent/tools.py` holds the warehouse tools Claude calls (`describe_table`, `sample_values`,
  `run_query`, `ask_user`), served by an MCP server inside the app.
- `agent/guards.py` holds the input guard, the SQL guard, masking and the decision log.
- `agent/session.py` saves each chat's session, private to its owner.
- `agent/db.py` reads the warehouse through a read-only role, with a row cap and a time limit.
- `app/` is the chat page and the `Answer` it draws.
- `docs/` holds the query rules and metric definitions Claude reads.

The app runs in Docker with the repo mounted, so edits reload by themselves.

## Your own Gold layer

Set `APP_DATABASE_URL` in `.env` to a read-only role on your own warehouse, using
`host.docker.internal` for a database on your machine, then restart. `WAREHOUSE_ADMIN_URL=… just
customers` adds loyalty customers to it.
