import html
import json
import os

import boto3
import psycopg2
from flask import Flask, jsonify, request

DB_HOST = os.environ.get("DB_HOST")
DB_PORT = os.environ.get("DB_PORT", "5432")
DB_NAME = os.environ.get("DB_NAME", "postgres")
DB_CREDENTIALS = json.loads(os.environ.get("DB_CREDENTIALS", "{}"))
BEDROCK_MODEL_ID = os.environ.get(
    "BEDROCK_MODEL_ID", "global.anthropic.claude-haiku-4-5-20251001-v1:0"
)

app = Flask(__name__)
bedrock = boto3.client("bedrock-runtime")


def get_db_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        dbname=DB_NAME,
        user=DB_CREDENTIALS.get("username"),
        password=DB_CREDENTIALS.get("password"),
        connect_timeout=5,
    )


def record_visit():
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                "CREATE TABLE IF NOT EXISTS visits ("
                "id SERIAL PRIMARY KEY, created_at TIMESTAMPTZ DEFAULT now())"
            )
            cur.execute("INSERT INTO visits DEFAULT VALUES")
            cur.execute("SELECT count(*) FROM visits")
            return cur.fetchone()[0]
    finally:
        conn.close()


PAGE_TEMPLATE = """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>YCOTEK Cloud Academy -- Demo</title>
  <style>
    body {{ font-family: -apple-system, Segoe UI, sans-serif; max-width: 640px; margin: 3rem auto; padding: 0 1rem; color: #1a1a1a; }}
    h1 {{ font-size: 1.4rem; }}
    .card {{ border: 1px solid #ddd; border-radius: 8px; padding: 1rem 1.25rem; margin: 1rem 0; }}
    textarea {{ width: 100%; box-sizing: border-box; padding: 0.5rem; font-family: inherit; }}
    button {{ padding: 0.5rem 1rem; cursor: pointer; }}
    #reply {{ white-space: pre-wrap; margin-top: 0.75rem; }}
    .err {{ color: #a33; }}
  </style>
</head>
<body>
  <h1>YCOTEK Cloud Academy demo environment</h1>
  <div class="card">
    <p>{visit_line}</p>
  </div>
  <div class="card">
    <p>Ask the Bedrock-backed feature a question. This call goes straight from this application tier to Amazon Bedrock over the private VPC endpoint, not through the separate Lambda function.</p>
    <textarea id="prompt" rows="3" placeholder="e.g. What is a VPC endpoint?"></textarea>
    <br><br>
    <button onclick="ask()">Ask</button>
    <div id="reply"></div>
  </div>
  <script>
    async function ask() {{
      const promptEl = document.getElementById('prompt');
      const replyEl = document.getElementById('reply');
      replyEl.textContent = 'Thinking...';
      try {{
        const res = await fetch('/api/ask', {{
          method: 'POST',
          headers: {{'Content-Type': 'application/json'}},
          body: JSON.stringify({{prompt: promptEl.value}})
        }});
        const data = await res.json();
        replyEl.textContent = data.reply || data.error || 'No response.';
      }} catch (e) {{
        replyEl.textContent = 'Request failed.';
      }}
    }}
  </script>
</body>
</html>
"""


@app.route("/healthz")
def healthz():
    return "ok", 200


@app.route("/")
def index():
    try:
        count = record_visit()
        visit_line = (
            f"This page has been visited {count} times, each one a row written "
            "to the RDS Postgres database over the private VPC endpoint path, "
            "with no NAT gateway and no public route out of the application subnet."
        )
    except Exception as exc:
        visit_line = f"Database check failed: {html.escape(str(exc))}"
    return PAGE_TEMPLATE.format(visit_line=visit_line)


@app.route("/api/ask", methods=["POST"])
def ask():
    body = request.get_json(silent=True) or {}
    prompt = (body.get("prompt") or "Say hello from the YCOTEK Cloud Academy demo.")[:1000]

    payload = json.dumps(
        {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 300,
            "messages": [{"role": "user", "content": prompt}],
        }
    )

    try:
        response = bedrock.invoke_model(
            modelId=BEDROCK_MODEL_ID,
            body=payload,
            contentType="application/json",
            accept="application/json",
        )
        result = json.loads(response["body"].read())
        return jsonify({"reply": result["content"][0]["text"]})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


if __name__ == "__main__":
    # dev-only; container entrypoint is gunicorn (see Dockerfile)
    app.run(host="0.0.0.0", port=8080)  # nosec B104
