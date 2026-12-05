import os, sys, gzip, hashlib
import psycopg2
from psycopg2.extras import execute_values

path = sys.argv[1]
limit = int(sys.argv[2]) if len(sys.argv) > 2 else 1_000_000

conn = psycopg2.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME", "breachdb"),
    user=os.getenv("DB_USER", "appuser"),
    password=os.environ["DB_PASSWORD"],
)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS breached (hash TEXT PRIMARY KEY)")

opener = gzip.open if path.endswith(".gz") else open
batch, total = [], 0
with opener(path, "rt", encoding="utf-8", errors="ignore") as f:
    for line in f:
        pw = line.rstrip("\n")
        if not pw:
            continue
        batch.append((hashlib.sha256(pw.encode()).hexdigest(),))
        total += 1
        if len(batch) == 10000:
            execute_values(cur, "INSERT INTO breached VALUES %s ON CONFLICT DO NOTHING", batch)
            conn.commit()
            batch = []
        if total >= limit:
            break
if batch:
    execute_values(cur, "INSERT INTO breached VALUES %s ON CONFLICT DO NOTHING", batch)
conn.commit()
cur.execute("SELECT count(*) FROM breached")
print("rows in breached:", cur.fetchone()[0])