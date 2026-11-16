"""Module 0's agent loop with a pretend model: think, act, observe, until the model says it is done."""

import sqlite3

MAX_TURNS = 5


def make_warehouse() -> sqlite3.Connection:
    """Build a tiny in-memory slice of the Gold layer."""
    db = sqlite3.connect(":memory:")
    db.executescript(
        """
        CREATE TABLE dim_date (date_key INTEGER, year INTEGER, quarter INTEGER);
        CREATE TABLE fact_sales (date_key INTEGER, txn_id TEXT, net_sales_amount REAL);
        INSERT INTO dim_date VALUES (20260715, 2026, 3), (20260820, 2026, 3), (20260410, 2026, 2);
        INSERT INTO fact_sales VALUES
            (20260715, 'T1', 1200.0), (20260715, 'T2', 800.0),
            (20260820, 'T3', 1500.0), (20260410, 'T4', 900.0);
        """
    )
    return db


def describe_tables(db: sqlite3.Connection) -> str:
    rows = db.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'").fetchall()
    return "\n".join(sql for _, sql in rows)


def run_query(db: sqlite3.Connection, sql: str) -> list[tuple]:
    return db.execute(sql).fetchall()


TOOLS = {"describe_tables": describe_tables, "run_query": run_query}


def pretend_model(question: str, history: list[dict]) -> dict:
    """Stand in for Claude: pick the next step from what has been observed so far."""
    if not history:
        return {"think": "I need to see the tables first.", "tool": "describe_tables", "args": {}}
    if len(history) == 1:
        sql = (
            "SELECT SUM(f.net_sales_amount) FROM fact_sales f "
            "JOIN dim_date d ON d.date_key = f.date_key WHERE d.year = 2026 AND d.quarter = 3"
        )
        return {"think": "fact_sales joins dim_date; sum Q3 2026.", "tool": "run_query", "args": {"sql": sql}}
    total = history[-1]["result"][0][0]
    return {"think": "I have the number.", "answer": f"Net sales in Q3 2026 were Rs {total:,.0f}."}


def run_agent(question: str) -> str:
    db = make_warehouse()
    history: list[dict] = []
    for turn in range(1, MAX_TURNS + 1):
        step = pretend_model(question, history)
        print(f"[{turn}] think: {step['think']}")
        if "answer" in step:
            return step["answer"]
        result = TOOLS[step["tool"]](db, **step["args"])
        print(f"[{turn}] act: {step['tool']}  observe: {str(result)[:70]}")
        history.append({"tool": step["tool"], "result": result})
    return "Stopped: hit the turn limit without an answer."


if __name__ == "__main__":
    print(run_agent("What were net sales in Q3 2026?"))
