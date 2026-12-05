import os, time, hashlib
import psycopg2
from flask import Flask, request, jsonify, render_template_string

app = Flask(__name__)

WEAK = ["123456", "password", "12345678", "qwerty", "123456789", "12345",
        "111111", "dragon", "baseball", "abc123", "football", "monkey",
        "letmein", "shadow", "master", "mustang", "superman", "1qaz2wsx"]

def get_conn():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        dbname=os.getenv("DB_NAME", "breachdb"),
        user=os.getenv("DB_USER", "appuser"),
        password=os.environ["DB_PASSWORD"],   # never hard-code this
    )

def sha(p):
    return hashlib.sha256(p.encode()).hexdigest()

def init_db():
    for _ in range(15):                        # wait for the DB to be ready
        try:
            with get_conn() as conn, conn.cursor() as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS breached (hash TEXT PRIMARY KEY)")
                cur.execute("CREATE TABLE IF NOT EXISTS stats (result TEXT PRIMARY KEY, count INTEGER NOT NULL DEFAULT 0)")
                for p in WEAK:
                    cur.execute("INSERT INTO breached VALUES (%s) ON CONFLICT DO NOTHING", (sha(p),))
                for r in ("found", "not_found"):
                    cur.execute("INSERT INTO stats VALUES (%s, 0) ON CONFLICT DO NOTHING", (r,))
            return
        except psycopg2.OperationalError:
            time.sleep(2)
    raise RuntimeError("Database not reachable")

init_db()

PAGE = """
<h2>Breached Password Check</h2>
<form method="post">
  <input type="password" name="password" placeholder="Enter a password" required>
  <button>Check</button>
</form>
{% if result is not none %}
  <p><b>{{ "Found in breach list - do NOT use it" if result else "Not found in our list" }}</b></p>
{% endif %}
<p><a href="/stats">Stats</a></p>
"""

@app.route("/", methods=["GET", "POST"])
def index():
    result = None
    if request.method == "POST":
        h = sha(request.form.get("password", ""))   # password is never stored or logged
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM breached WHERE hash = %s", (h,))
            result = cur.fetchone() is not None
            cur.execute("UPDATE stats SET count = count + 1 WHERE result = %s",
                        ("found" if result else "not_found",))
    return render_template_string(PAGE, result=result)

@app.route("/stats")
def stats():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT result, count FROM stats")
        return jsonify(dict(cur.fetchall()))