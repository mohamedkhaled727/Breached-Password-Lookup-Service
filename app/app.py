import os, time, hashlib
import psycopg2
from flask import Flask, request, jsonify, render_template_string
from flask import redirect, url_for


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
                cur.execute("SELECT pg_advisory_xact_lock(1234)")   # only one worker sets up at a time
                cur.execute("CREATE TABLE IF NOT EXISTS breached (hash TEXT PRIMARY KEY)")
                cur.execute("CREATE TABLE IF NOT EXISTS stats (result TEXT PRIMARY KEY, count INTEGER NOT NULL DEFAULT 0)")
                for p in WEAK:
                    cur.execute("INSERT INTO breached VALUES (%s) ON CONFLICT DO NOTHING", (sha(p),))
                for r in ("found", "not_found"):
                    cur.execute("INSERT INTO stats VALUES (%s, 0) ON CONFLICT DO NOTHING", (r,))
            return
        except psycopg2.Error:                 # connection errors and setup races: wait and retry
            time.sleep(2)
    raise RuntimeError("Database not reachable")

init_db()

PAGE = """
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Breached Password Check</title>
<style>
  :root { --bg:#0f172a; --card:#1e293b; --text:#e2e8f0; --muted:#94a3b8;
          --accent:#38bdf8; --bad:#ef4444; --good:#22c55e; }
  * { box-sizing: border-box; }
  body { margin:0; min-height:100vh; display:flex; align-items:center;
         justify-content:center; background:var(--bg); color:var(--text);
         font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; padding:16px; }
  .card { background:var(--card); width:100%; max-width:440px; padding:32px;
          border-radius:16px; box-shadow:0 10px 30px rgba(0,0,0,.4); }
  h1 { margin:0 0 6px; font-size:1.5rem; }
  .sub { color:var(--muted); margin:0 0 24px; font-size:.95rem; }
  .row { display:flex; gap:8px; }
  input { flex:1; padding:12px 14px; border-radius:10px; border:1px solid #334155;
          background:#0f172a; color:var(--text); font-size:1rem; }
  input:focus { outline:2px solid var(--accent); border-color:transparent; }
  button { padding:12px 18px; border:0; border-radius:10px; cursor:pointer;
           background:var(--accent); color:#0f172a; font-weight:600; font-size:1rem; }
  button:hover { filter:brightness(1.1); }
  .toggle { background:#334155; color:var(--text); padding:12px; font-weight:400; }
  .result { margin-top:20px; padding:16px; border-radius:12px; font-weight:600; }
  .bad  { background:rgba(239,68,68,.15); border:1px solid var(--bad);  color:#fca5a5; }
  .good { background:rgba(34,197,94,.15); border:1px solid var(--good); color:#86efac; }
  .result small { display:block; margin-top:6px; font-weight:400; color:var(--muted); }
  .stats { display:flex; gap:12px; margin-top:24px; }
  .stat { flex:1; background:#0f172a; border-radius:12px; padding:14px; text-align:center; }
  .stat b { display:block; font-size:1.5rem; }
  .stat span { color:var(--muted); font-size:.8rem; }
  .foot { margin-top:20px; font-size:.8rem; color:var(--muted); text-align:center; }
  a { color:var(--accent); }
</style>
</head>
<body>
<div class="card">
  <h1>&#128274; Breached Password Check</h1>
  <p class="sub">Find out if a password appears in a known breach list.</p>

  <form method="post" autocomplete="off">
    <div class="row">
      <input id="pw" type="password" name="password" placeholder="Enter a password" required>
      <button type="button" class="toggle" onclick="
        var p=document.getElementById('pw');
        p.type = p.type==='password' ? 'text' : 'password';">&#128065;</button>
      <button type="submit">Check</button>
    </div>
  </form>

  {% if result is not none %}
    {% if result %}
      <div class="result bad">&#9888;&#65039; Found in the breach list
        <small>Do not use this password anywhere.</small></div>
    {% else %}
      <div class="result good">&#10003; Not found in our list
        <small>That only means it is not in our small list, not that it is strong.</small></div>
    {% endif %}
  {% endif %}

  <div class="stats">
    <div class="stat"><b>{{ found }}</b><span>Found</span></div>
    <div class="stat"><b>{{ not_found }}</b><span>Not found</span></div>
  </div>

  <p class="foot">Your password is never stored or logged. Only its SHA-256 hash is compared.
    &middot; <a href="/stats">JSON stats</a></p>
</div>
</body>
</html>
"""

@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        h = sha(request.form.get("password", ""))   # password is never stored or logged
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM breached WHERE hash = %s", (h,))
            hit = cur.fetchone() is not None
            cur.execute("UPDATE stats SET count = count + 1 WHERE result = %s",
                        ("found" if hit else "not_found",))
        return redirect(url_for("index", r="found" if hit else "not_found"))

    r = request.args.get("r")
    result = True if r == "found" else False if r == "not_found" else None
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT result, count FROM stats")
        s = dict(cur.fetchall())
    return render_template_string(PAGE, result=result,
                                  found=s.get("found", 0),
                                  not_found=s.get("not_found", 0))

@app.route("/stats")
def stats():
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT result, count FROM stats")
        return jsonify(dict(cur.fetchall()))