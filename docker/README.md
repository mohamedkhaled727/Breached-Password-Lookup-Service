# Stage 2: Containers

The app and the database run as two containers on one Docker network. The database files live in a named volume, so they survive deleting the container.

Replace `<your-password>` with your password. Never commit it.

## Files

- `docker/Dockerfile`: builds the app image (`python:3.12-slim`, Gunicorn on port 8000).
- `.dockerignore` (repo root): keeps the virtual environment, caches and wordlists out of the image.

## Build

Run from the repository root:

```bash
docker build -f docker/Dockerfile -t breach-app .
docker images breach-app
```

Image size: 177 MB.

## Network, volume and containers

```bash
docker network create breach-net
docker volume create breach-data

docker run -d --name breach-db --network breach-net \
  -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=<your-password> -e POSTGRES_DB=breachdb \
  -v breach-data:/var/lib/postgresql/data postgres:17

sleep 5

docker run -d --name breach-app --network breach-net \
  -e DB_HOST=breach-db -e DB_PASSWORD=<your-password> -p 8081:8000 breach-app
```

The app reaches the database by the container name `breach-db`, because containers on the same user-defined network resolve each other by name. The database uses `postgres:17` (the VM uses PostgreSQL 18).

Open `http://<vm-ip>:8081`.

## Load the data

```bash
gunzip -c /usr/share/wordlists/rockyou.txt.gz | head -n 1000000 > /tmp/rock1m.txt
docker cp /tmp/rock1m.txt breach-app:/tmp/rock1m.txt
docker exec breach-app python load_passwords.py /tmp/rock1m.txt 1000000
rm /tmp/rock1m.txt
```

Expected: `rows in breached: 999997`.

## Volume test

```bash
curl http://127.0.0.1:8081/stats
docker exec breach-db psql -U appuser -d breachdb -c "SELECT count(*) FROM breached;"

docker rm -f breach-db
docker volume ls

docker run -d --name breach-db --network breach-net \
  -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=<your-password> -e POSTGRES_DB=breachdb \
  -v breach-data:/var/lib/postgresql/data postgres:17
sleep 8
docker restart breach-app

curl http://127.0.0.1:8081/stats
docker exec breach-db psql -U appuser -d breachdb -c "SELECT count(*) FROM breached;"
```

Result: the counters and the 999,997 rows were identical before and after, because the data is in the `breach-data` volume and not in the container.

## Measurements

```bash
docker stats --no-stream
docker system df -v | grep -E "breach|VOLUME NAME"
```

| Item | Value |
|---|---|
| App image | 177 MB |
| `postgres:17` image | 471 MB |
| `breach-data` volume | 676.7 MB |
| Idle memory, `breach-app` | 48.9 MiB |
| Idle memory, `breach-db` | 73.7 MiB |
| Restart to first answer | 2.44 s (1 run) |

## Problem encountered: start-up race

With 2 Gunicorn workers starting on an empty database, both ran `CREATE TABLE IF NOT EXISTS` at the same moment. PostgreSQL let one succeed and raised `duplicate key value violates unique constraint "pg_type_typname_nsp_index"` in the other, so the worker crashed and the container exited.

It did not appear on the VM because the tables already existed by then. Fix: `init_db()` takes a PostgreSQL advisory lock (`pg_advisory_xact_lock`) so only one worker does the setup at a time, and it retries on any `psycopg2.Error`.

This also matters on Kubernetes, where several replicas start against one empty database.
