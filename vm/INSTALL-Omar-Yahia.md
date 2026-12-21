# Stage 1: VM Deployment Guide

**Authors:** Omar Yasser and Yahia Galal
**Project:** CET 322, Breached-Password Lookup Service, Team 12

This guide shows how we deployed the service on a virtual machine, step by step, so anyone can repeat it from scratch. Everything was installed by hand inside one VM.

> Replace `abc12345` with a password of your choice (letters and digits only). Never commit a real password.

## Overview

**Environment:** Kali Linux guest on VMware Workstation, NAT network, PostgreSQL 18, Nginx, Gunicorn, Python 3 venv.

**How a request travels inside the VM:**

```
Host browser --(port 80)--> Nginx --(port 8000)--> Gunicorn + Flask --(port 5432)--> PostgreSQL
```

| Program | Port | Listens on | Role |
|---|---|---|---|
| Nginx | 80 | all interfaces | Receives visitors and forwards requests to Gunicorn |
| Gunicorn | 8000 | 127.0.0.1 only | Runs the Flask app with 2 workers |
| Flask | none | runs inside Gunicorn | Hashes the password and queries the database |
| PostgreSQL | 5432 | localhost only | Stores the hashes and the counters |

systemd starts Gunicorn at boot and restarts it if it crashes.

---

## Step 1: Create the VM

**Goal:** get an isolated machine to install everything on, so the host stays clean.

1. Download the Kali Linux **Installer** ISO (64-bit).
2. In VMware Workstation, create a Linux VM with about 4 GB RAM, 2 to 4 CPUs and 40 GB or more of disk.
3. Set the network adapter to **NAT**, with **Connected** and **Connect at power on** ticked.
4. Install Kali. At software selection, keep only the standard system utilities and the SSH server.

**Why NAT:** the VM reaches the internet through the host, and the host can still reach the VM.

**Check:** on the Windows host, the services **VMware NAT Service** and **VMware DHCP Service** must be running (`services.msc`). Inside the VM, `eth0` must be UP.

**Screenshot:** `<VM settings and eth0 UP>`

## Step 2: Install the packages

**Goal:** install the web server, the database, Python tools and git.

```bash
sudo apt update
sudo apt install -y nginx postgresql python3-venv python3-pip git libpq-dev
sudo systemctl enable --now postgresql nginx
```

| Part | Meaning |
|---|---|
| `apt update` | Refreshes the list of available packages. It installs nothing. |
| `apt install -y` | Installs the packages and answers "yes" automatically. |
| `systemctl enable --now` | Starts the service now and at every boot. |

| Package | Why we need it |
|---|---|
| `nginx` | Front web server on port 80 |
| `postgresql` | The database |
| `python3-venv` | Isolated Python environment for the project |
| `python3-pip` | Installs the Python libraries |
| `git` | Downloads the code |
| `libpq-dev` | Files Python needs to talk to PostgreSQL |

**Check:**

```bash
systemctl status postgresql nginx --no-pager
pg_lsclusters
```

Both services must be `active`. `pg_lsclusters` must show version **18** as `online` on port **5432**. An empty old version 17 cluster can be removed with `sudo pg_dropcluster 17 main`.

**Screenshot:** `<status output and pg_lsclusters>`

## Step 3: Create the database

**Goal:** make an empty database and a dedicated user for the app.

Run these one at a time:

```bash
sudo -u postgres psql -c "CREATE USER appuser WITH PASSWORD 'abc12345';"
sudo -u postgres psql -c "CREATE DATABASE breachdb OWNER appuser;"
sudo -u postgres psql -d breachdb -c "GRANT ALL ON SCHEMA public TO appuser;"
```

- `sudo -u postgres` runs the command as PostgreSQL's administrator account.
- `psql -c` runs one SQL command.
- `-d` selects the database.
- We use a separate `appuser` instead of the administrator, so the app only gets the rights it needs (least privilege).

**Test the login:**

```bash
PGPASSWORD='abc12345' psql -h localhost -U appuser -d breachdb -c "select 1;"
```

Expected: a table with the value `1`. This proves the user, the password and the database all work.

**Screenshot:** `<select 1 result>`

## Step 4: Get the code

**Goal:** copy the project onto the VM.

The repository is private, so the VM authenticates with a read-only **deploy key**.

```bash
ssh-keygen -t ed25519 -C "kali-vm"
cat ~/.ssh/id_ed25519.pub
```

Copy the printed public key to GitHub: **Repository, Settings, Deploy keys, Add deploy key**, with write access unticked. Then:

```bash
git clone git@github.com:mohamedkhaled727/Breached-Password-Lookup-Service.git ~/projectt
```

The key is read-only, so all code changes are made on a laptop, pushed, and then pulled on the VM:

```bash
cd ~/projectt && git pull
```

**Check:** `ls ~/projectt` shows `app`, `docker`, `k8s` and the other folders.

**Screenshot:** `<ls ~/projectt>`

## Step 5: Set up and test the app

**Goal:** make sure the app works by itself before turning it into a service.

```bash
cd ~/projectt/app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export DB_PASSWORD='abc12345'
gunicorn -w 2 -b 127.0.0.1:8000 app:app
```

| Part | Meaning |
|---|---|
| `python3 -m venv venv` | Creates an isolated Python environment in the folder `venv` |
| `source venv/bin/activate` | Enters that environment |
| `pip install -r requirements.txt` | Installs Flask, Gunicorn and psycopg2 |
| `export DB_PASSWORD=...` | The app reads the database password from this variable, so it is never written in the code |
| `-w 2` | Two Gunicorn workers |
| `-b 127.0.0.1:8000` | Listen on port 8000, reachable from inside the VM only |
| `app:app` | File `app.py`, variable `app` |

In a second terminal:

```bash
curl http://127.0.0.1:8000/stats
```

Expected: `{"found":0,"not_found":0}`. Stop Gunicorn with Ctrl+C.

**Screenshot:** `<stats output>`

## Step 6: Load the password data

**Goal:** fill the `breached` table with SHA-256 hashes of the first 1,000,000 passwords of the RockYou wordlist, which ships with Kali.

```bash
cd ~/projectt/app
source venv/bin/activate
export DB_PASSWORD='abc12345'
python load_passwords.py /usr/share/wordlists/rockyou.txt.gz 1000000
```

Expected: `rows in breached: 999997`. It is a little below one million because identical hashes are stored once. If the wordlist is missing, run `sudo apt install -y wordlists`.

Database size check:

```bash
sudo -u postgres psql -d breachdb -c "SELECT pg_size_pretty(pg_database_size('breachdb'));"
```

**Our result:** `<fill in>`

**Screenshot:** `<row count and size>`

## Step 7: Run the app as a service

**Goal:** make the app start at boot and restart after a crash, without a terminal kept open.

Create `/etc/systemd/system/breach.service` on the VM only (it contains the password, so it is never committed):

```ini
[Unit]
Description=Breach lookup app
After=network.target postgresql.service

[Service]
User=kali
WorkingDirectory=/home/kali/projectt/app
Environment=DB_PASSWORD=abc12345
ExecStart=/home/kali/projectt/app/venv/bin/gunicorn -w 2 -b 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

| Line | Meaning |
|---|---|
| `After=...` | Start only after the network and PostgreSQL are up |
| `User=kali` | Run as a normal user, not as root |
| `Environment=` | Gives the app its database password |
| `ExecStart=` | The command that starts Gunicorn, with the full path to the venv |
| `Restart=always` | Start it again if it exits or crashes |
| `WantedBy=multi-user.target` | Start it at boot |

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now breach
sudo systemctl status breach --no-pager
```

**Check:** the status shows `active (running)`.

**Screenshot:** `<service status>`

## Step 8: Put Nginx in front

**Goal:** let visitors use port 80 while Gunicorn stays hidden on 127.0.0.1.

```bash
sudo nano /etc/nginx/sites-available/breach
```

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

- `listen 80` accepts web traffic.
- `proxy_pass` forwards each request to Gunicorn.
- The two `proxy_set_header` lines pass the requested host name and the visitor's IP to the app.

```bash
sudo ln -s /etc/nginx/sites-available/breach /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
curl http://127.0.0.1
```

`nginx -t` checks the configuration before it is applied. The default site is removed so it does not answer instead of ours.

**Screenshot:** `<nginx -t and curl output>`

## Step 9: Open it from the host

Find the VM address:

```bash
ip -br a
```

Open `http://<vm-ip>` in the browser of the host machine.

**Checks:**

- `123456` and `iloveyou` report "found".
- A random string reports "not found".
- `/stats` shows the counters changing.

**Screenshot:** `<browser: found and not found>`

---

## Behaviour tests

```bash
# Stopped by hand: stays down, Nginx returns 502
sudo systemctl stop breach
curl -i http://127.0.0.1/
sudo systemctl start breach

# Crashed: systemd restarts it (Restart=always)
sudo pkill -f gunicorn
sleep 5
sudo systemctl status breach --no-pager
```

A **502** means Nginx is running but cannot reach the app behind it. systemd restarts a crashed service, but it does not restart one that was stopped on purpose.

**Our result:** `<fill in>`

## Measurements

Measure these on our own VM and write the numbers we got.

| Measure | Our result | How we measured |
|---|---|---|
| Restart to first answer | `<fill in>` | `time (sudo systemctl restart breach; until curl -s http://127.0.0.1:8000/stats > /dev/null; do sleep 0.2; done)` |
| App memory, idle | `<fill in>` | `<command>` |
| Database memory, idle | `<fill in>` | `<command>` |
| Database size | `<fill in>` | `SELECT pg_size_pretty(pg_database_size('breachdb'));` |

## Troubleshooting log

| Problem | Cause | Fix |
|---|---|---|
| `apt` returns 404 errors | Stale package list | Run `sudo apt update` again |
| VM has no network (`eth0` DOWN, no carrier) | VMware NAT Service was disabled and failed to start (error 1067) | Restore Defaults in the Virtual Network Editor, set the service to Automatic, start it |
| `git clone` returns 403 with a token | The token had no Contents permission | Used an SSH deploy key instead |
| Cloned folder is empty | The code had not been pushed yet | Push from the laptop, then `git pull` |
| `psql` runs two commands as one | Two commands were pasted together | Run psql commands one line at a time |
| Gunicorn says "Database not reachable" | The database password does not match `DB_PASSWORD` | `ALTER USER appuser WITH PASSWORD '...'` and export the same value |
