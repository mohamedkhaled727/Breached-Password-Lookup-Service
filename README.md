# Breached-Password Lookup Service: One Service, Four Ways

CET 322 Introduction to Cloud Computing, Course Project (Track D: Cybersecurity)

A small web service that tells a user whether a password appears in a list of known breached passwords. The same service is deployed four ways (virtual machine, containers, Kubernetes, hybrid) and the deployments are compared using our own measurements.

> The password a user types is **never stored or logged**. The app computes its SHA-256 hash and compares only the hash with the database.

## Team

| Member | Role |
|---|---|
| Mohamed Khaled | Team lead + Stage 4 (hybrid) |
| Youssef Medhat | Application developer |
| Yahia galal | VM engineer |
| Shehab el din yousry | Container engineer |
| Adham Tarek | Kubernetes engineer |
| Abdelrahman Tarek | Measurement lead |
| Omar Yasser | Documentation and demo lead |

## Architecture

```
Browser --> Flask app (Gunicorn) --> PostgreSQL
                                     |- breached (hash)   ~1,000,000 SHA-256 hashes
                                     |- stats (result, count)
```

Two components that communicate:

1. **Web app** (Python, Flask, Gunicorn): a form page, a `/stats` JSON endpoint.
2. **Database** (PostgreSQL): the `breached` table of password hashes and the `stats` table of found / not-found counters.

The app reads its database settings from environment variables, so the same code runs unchanged in all four deployments.

| Variable | Default | Meaning |
|---|---|---|
| `DB_HOST` | `localhost` | Database host |
| `DB_PORT` | `5432` | Database port |
| `DB_NAME` | `breachdb` | Database name |
| `DB_USER` | `appuser` | Database user |
| `DB_PASSWORD` | _(required)_ | Database password. Never commit it. |

## Repository layout

```
app/            Flask app, requirements, password loader
vm/             Stage 1: VM installation steps (INSTALL.md)
docker/         Stage 2: Dockerfile and notes
k8s/            Stage 3: Kubernetes YAML files
docs/           Diagrams, screenshots, report material
measurements/   Raw numbers for the comparison table
```

## Data

The `breached` table is filled from the **RockYou** wordlist, an openly published list of leaked passwords that ships with Kali Linux (`/usr/share/wordlists/rockyou.txt.gz`).

- We use the **first 1,000,000 lines**, the same subset in every deployment so the comparison is fair.
- Only **SHA-256 hashes** are stored, never the plain passwords.
- The wordlist and its hashes are **not committed** to this repository (`.gitignore`).
- Result: **999,997 rows** (a few lines hash to the same value as an earlier one).
- The app also inserts a small built-in list of 18 weak passwords on first start.

Load the data with:

```bash
export DB_PASSWORD='<your-password>'
python app/load_passwords.py /usr/share/wordlists/rockyou.txt.gz 1000000
```

## Stage 1: Virtual machine

**Environment:** Kali Linux guest on VMware Workstation, NAT network, PostgreSQL 18, Nginx, Gunicorn. Full steps are in [`vm/INSTALL.md`](vm/INSTALL.md).

Summary:

```bash
# 1. Packages
sudo apt update
sudo apt install -y nginx postgresql python3-venv python3-pip git libpq-dev
sudo systemctl enable --now postgresql nginx

# 2. Database (run one at a time)
sudo -u postgres psql -c "CREATE USER appuser WITH PASSWORD '<your-password>';"
sudo -u postgres psql -c "CREATE DATABASE breachdb OWNER appuser;"

# 3. App
git clone <repo-url> ~/projectt
cd ~/projectt/app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. Load the data (see the Data section)
```

**Run Gunicorn as a service.** Create `/etc/systemd/system/breach.service` on the VM only (it contains the password, so it is not in the repo):

```ini
[Unit]
Description=Breach lookup app
After=network.target postgresql.service

[Service]
User=<vm-user>
WorkingDirectory=/home/<vm-user>/projectt/app
Environment=DB_PASSWORD=<your-password>
ExecStart=/home/<vm-user>/projectt/app/venv/bin/gunicorn -w 2 -b 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now breach
```

**Nginx** (`/etc/nginx/sites-available/breach`):

```nginx
server {
    listen 80;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/breach /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

**Check:** open `http://<vm-ip>` in the host browser. `123456` must say "found", a random string "not found".

## Stage 2: Containers

Two containers on one Docker network, with the database data in a named volume.

```bash
# Build the app image (from the repo root)
docker build -f docker/Dockerfile -t breach-app .

# Network and volume
docker network create breach-net
docker volume create breach-data

# Database container
docker run -d --name breach-db --network breach-net \
  -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=<your-password> -e POSTGRES_DB=breachdb \
  -v breach-data:/var/lib/postgresql/data postgres:17

# App container (finds the database by its container name)
docker run -d --name breach-app --network breach-net \
  -e DB_HOST=breach-db -e DB_PASSWORD=<your-password> -p 8081:8000 breach-app

# Load the same 1,000,000 passwords
gunzip -c /usr/share/wordlists/rockyou.txt.gz | head -n 1000000 > /tmp/rock1m.txt
docker cp /tmp/rock1m.txt breach-app:/tmp/rock1m.txt
docker exec breach-app python load_passwords.py /tmp/rock1m.txt 1000000
rm /tmp/rock1m.txt
```

Open `http://<vm-ip>:8081`.

**Volume test (data survives deleting the database container):**

```bash
curl http://127.0.0.1:8081/stats        # note the counts
docker rm -f breach-db
docker run -d --name breach-db --network breach-net \
  -e POSTGRES_USER=appuser -e POSTGRES_PASSWORD=<your-password> -e POSTGRES_DB=breachdb \
  -v breach-data:/var/lib/postgresql/data postgres:17
sleep 8
docker restart breach-app
curl http://127.0.0.1:8081/stats        # counts are unchanged
```

Note: the VM uses PostgreSQL 18, the container uses `postgres:17`.

## Stage 3: Kubernetes (minikube)

**Environment:** minikube with the Docker driver on a Windows laptop. YAML files are in [`k8s/`](k8s/):

- `k8s/postgres.yaml`: a PersistentVolumeClaim, a single-replica database Deployment and a ClusterIP Service named `breach-db`.
- `k8s/app.yaml`: the app Deployment with **2 replicas** and a NodePort Service named `breach-app`, with a readiness probe on `/stats`.

The database password is stored in a Kubernetes Secret created from the command line, so it never enters the repository.

```powershell
# Cluster and image
minikube start --driver=docker --memory=3072 --cpus=2
minikube image build -t breach-app -f docker/Dockerfile .

# Secret and database
kubectl create secret generic breach-secret --from-literal=DB_PASSWORD=<your-password>
kubectl apply -f k8s/postgres.yaml

# App (2 replicas)
kubectl apply -f k8s/app.yaml
kubectl get pods -l app=breach-app

# Open it
kubectl port-forward svc/breach-app 8080:80
```

Load the data (copy the 1M-line file to the laptop first, and use a relative path, because `kubectl cp` treats `C:` as a pod name):

```powershell
$pod = kubectl get pod -l app=breach-app -o jsonpath="{.items[0].metadata.name}"
kubectl cp rock1m.txt ${pod}:/tmp/rock1m.txt
kubectl exec $pod -- python load_passwords.py /tmp/rock1m.txt 1000000
```

**Self-healing:** deleting one app Pod (`kubectl delete pod <name>`) made the Deployment's ReplicaSet create a replacement within seconds, and it was ready (1/1) after about 17 s. The service kept answering on the other replica.

**Scaling:** `kubectl scale deployment breach-app --replicas=4` gave four ready Pods in about 17 s. `--replicas=2` scaled back down.

## Stage 4: Hybrid

_To be completed in Week 12._ Design: the database runs on the VM from Stage 1, the application runs as a Deployment on the minikube cluster and connects to the database using the VM's IP address. Data must still be present after the application Pods are deleted.

## Measurements

Raw numbers are in [`measurements/`](measurements/).

| Measure | VM | Containers | Kubernetes | Hybrid |
|---|---|---|---|---|
| Time to start | 1.02 s | 2.44 s | about 17 s | TBD |
| Disk used | DB 223 MB | image 177 MB, volume 676.7 MB | not measured | TBD |
| Idle memory | app 59 MB, DB 99 MB | app 49 MiB, DB 74 MiB | app 56 to 57 Mi, DB 269 Mi | TBD |
| App stopped or crashed | stop stays down; crash restarted | `kill` stays down; crash restarted with policy | replaced automatically | TBD |
| Run four copies | not tested | not tested | one command | TBD |

Full details and method notes are in [`measurements/results.md`](measurements/results.md). Start-up figures are single runs, with the restart inside the timer. The VM and container numbers were taken inside the Kali VM, and the Kubernetes numbers on the Windows laptop, so they are not directly comparable.

## Known issues and lessons

- **Start-up race between workers.** With several Gunicorn workers starting on an empty database, two `CREATE TABLE` statements collided. Fixed with a PostgreSQL advisory lock in `init_db()`.
- **Form resubmission.** Refreshing after a check re-ran it and inflated the counters. Fixed with a Post/Redirect/Get pattern.
- **VMware NAT service disabled.** The VM had no network until the VMware NAT Service was repaired.

## Security and data rules

- Only openly published data is used. No real personal records.
- No real passwords or keys in this repository. Passwords in the commands above are placeholders.
- All experiments run on machines owned by the team.

## Use of AI tools

An AI assistant (Claude) was used to help write and debug the application code, configuration and documentation. Every team member is expected to be able to explain the submitted work.

## References

- Docker documentation: docs.docker.com
- Kubernetes documentation: kubernetes.io/docs
- minikube documentation: minikube.sigs.k8s.io/docs
- RockYou wordlist, as distributed with Kali Linux
