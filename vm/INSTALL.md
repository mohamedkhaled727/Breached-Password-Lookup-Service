# Stage 1: Virtual machine installation

Steps to repeat the VM deployment from scratch.

**Environment:** Kali Linux guest on VMware Workstation (NAT network), PostgreSQL 18, Nginx, Gunicorn, Python 3 venv.

Replace `<your-password>` with a password of your choice (letters and digits only). Never commit it.

## 1. Create the VM

1. Download the Kali Linux **Installer** ISO (64-bit).
2. In VMware create a Linux VM with about 4 GB RAM, 2 to 4 CPUs and 40+ GB disk.
3. Network adapter: **NAT**, with **Connected** and **Connect at power on** ticked.
4. Install Kali. At software selection keep only the standard system utilities and the SSH server.

On the Windows host, **VMware NAT Service** and **VMware DHCP Service** must be running (`services.msc`). If the VM shows `eth0` DOWN with "no carrier", start the NAT service (see Troubleshooting).

## 2. Install packages

```bash
sudo apt update
sudo apt install -y nginx postgresql python3-venv python3-pip git libpq-dev
sudo systemctl enable --now postgresql nginx
```

If `apt` returns 404 errors, the package list is stale: run `sudo apt update` again. If a prompt offers to upgrade the PostgreSQL cluster, accept it, and accept the default services in the "which services should be restarted" screen.

Check the PostgreSQL cluster:

```bash
pg_lsclusters
```

Version 18 must be `online` on port 5432. An empty old 17 cluster can be removed with `sudo pg_dropcluster 17 main`.

## 3. Create the database

Run these one at a time:

```bash
sudo -u postgres psql -c "CREATE USER appuser WITH PASSWORD '<your-password>';"
sudo -u postgres psql -c "CREATE DATABASE breachdb OWNER appuser;"
sudo -u postgres psql -d breachdb -c "GRANT ALL ON SCHEMA public TO appuser;"
```

Test the login:

```bash
PGPASSWORD='<your-password>' psql -h localhost -U appuser -d breachdb -c "select 1;"
```

## 4. Get the code

The repository is private, so the VM uses a read-only deploy key.

```bash
ssh-keygen -t ed25519 -C "kali-vm"
cat ~/.ssh/id_ed25519.pub
```

Add the public key on GitHub: **Repo, Settings, Deploy keys, Add deploy key** (write access unticked). Then:

```bash
git clone git@github.com:mohamedkhaled727/Breached-Password-Lookup-Service.git ~/projectt
```

Because the key is read-only, all changes are made on a laptop, pushed, and then pulled on the VM with `git pull`.

## 5. Set up and test the app

```bash
cd ~/projectt/app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export DB_PASSWORD='<your-password>'
gunicorn -w 2 -b 127.0.0.1:8000 app:app
```

In a second terminal:

```bash
curl http://127.0.0.1:8000/stats
```

Expected: `{"found":0,"not_found":0}`. Stop Gunicorn with Ctrl+C.

## 6. Load the password data

The RockYou wordlist ships with Kali. The first 1,000,000 lines are loaded as SHA-256 hashes (the same subset is used in every deployment).

```bash
cd ~/projectt/app
source venv/bin/activate
export DB_PASSWORD='<your-password>'
python load_passwords.py /usr/share/wordlists/rockyou.txt.gz 1000000
```

Expected: `rows in breached: 999997`. If the wordlist is missing, run `sudo apt install -y wordlists`.

Database size check:

```bash
sudo -u postgres psql -d breachdb -c "SELECT pg_size_pretty(pg_database_size('breachdb'));"
```

Result: 223 MB.

## 7. Run the app as a service

Create `/etc/systemd/system/breach.service` on the VM only (it contains the password, so it is not in the repository):

```ini
[Unit]
Description=Breach lookup app
After=network.target postgresql.service

[Service]
User=kali
WorkingDirectory=/home/kali/projectt/app
Environment=DB_PASSWORD=<your-password>
ExecStart=/home/kali/projectt/app/venv/bin/gunicorn -w 2 -b 127.0.0.1:8000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now breach
sudo systemctl status breach --no-pager
```

## 8. Put Nginx in front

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

```bash
sudo ln -s /etc/nginx/sites-available/breach /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
curl http://127.0.0.1
```

## 9. Open it from the host

Find the VM address with `ip -br a` (ours was `192.168.71.128`) and open `http://<vm-ip>` in the host browser.

Checks:

- `123456` and `iloveyou` report "found".
- A random string reports "not found".
- `/stats` shows the counters changing.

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

## Troubleshooting log

| Problem | Cause | Fix |
|---|---|---|
| `apt` 404 errors on install | Stale package list, one mirror not resolving | `sudo apt update`, use the official Kali source |
| `git clone` returned 403 with a token | Fine-grained token without Contents access | Switched to an SSH deploy key |
| Cloned folder was empty | App files had not been pushed | Pushed from the laptop, then `git pull` |
| Gunicorn: "Database not reachable" | Database password did not match `DB_PASSWORD` | `ALTER USER appuser WITH PASSWORD ...` and export the same value |
| `psql` read two commands as one | Pasted `\c` and SQL together | Run psql commands one line at a time |
| VM had no network (`eth0` DOWN, no carrier) | VMware NAT Service was disabled and crashed on start (error 1067) | Restore Defaults in the Virtual Network Editor, set the service to Automatic, start it |
