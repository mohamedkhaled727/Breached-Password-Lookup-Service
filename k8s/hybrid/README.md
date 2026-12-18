# Stage 4: Hybrid

The app runs on **Kubernetes** (minikube on the Windows laptop). The database stays on the **Kali VM** from Stage 1. The app reaches the database over the VMware network, using the VM's IP address.

Replace `<your-password>` with the VM database password. Never commit it.

## Architecture

```
 Laptop (Windows)                                 Kali VM (VMware, NAT network)
 ┌──────────────────────────────────┐             ┌──────────────────────────────┐
 │ minikube                         │             │                              │
 │                                  │   TCP 5432  │  PostgreSQL 18               │
 │  Service breach-app-hybrid       │ ──────────▶ │  database breachdb           │
 │        │                         │  DB_HOST =  │  999,997 SHA-256 hashes      │
 │        ▼                         │  VM's IP    │  + stats counters            │
 │  Pod ─ Pod   (2 replicas)        │             │                              │
 │  Secret breach-vm-secret         │             │                              │
 └──────────────────────────────────┘             └──────────────────────────────┘
```

| Part | Where | Why it is placed there |
|---|---|---|
| App (Flask + Gunicorn) | Kubernetes, Deployment `breach-app-hybrid`, 2 replicas | The app holds no data, so it benefits from Kubernetes: self-healing (a deleted Pod is replaced) and scaling with one command. |
| Database (PostgreSQL 18) | Kali VM from Stage 1 | The data lives outside the cluster on a stable machine. Deleting Pods, or even the whole cluster, cannot touch it. The VM already holds the 999,997 rows. |
| Password | Kubernetes Secret `breach-vm-secret` | Created from the command line, so it never appears in a file or in this repository. |
| Link between them | `DB_HOST` set to the VM's IP | The same app image as Stage 3. Only the database address changes. |

This mirrors a common real-world pattern: stateless apps move to Kubernetes, while databases stay on existing servers.

## Files

- `k8s/hybrid/app.yaml`: the Deployment (2 replicas, `DB_HOST` = VM IP, password from the Secret, readiness probe on `/stats`) and a NodePort Service. Labels are `app: breach-app-hybrid`, so the Stage 3 Service never sends traffic to these Pods.

## Steps

### 1. On the VM: let PostgreSQL accept connections from the VMware network

```bash
ip -4 addr show eth0          # note the VM IP (ours: 192.168.71.128)

sudo -u postgres psql -c "ALTER SYSTEM SET listen_addresses = '*';"
echo "host breachdb appuser 192.168.71.0/24 scram-sha-256" | sudo tee -a /etc/postgresql/18/main/pg_hba.conf
sudo systemctl restart postgresql

sudo ss -tlnp | grep 5432     # must show 0.0.0.0:5432
```

The `pg_hba.conf` line allows only user `appuser`, only database `breachdb`, only from the VMware network, and only with a password.

### 2. From the cluster: test the connection before writing any YAML

```powershell
kubectl run pgtest --rm -it --image=postgres:17 --restart=Never -- psql -h 192.168.71.128 -U appuser -d breachdb -c "select count(*) from breached;"
```

Type the VM database password when asked. Expected: `999997`. The test Pod deletes itself.

### 3. Create the Secret and deploy

```powershell
kubectl create secret generic breach-vm-secret --from-literal=DB_PASSWORD=<your-password>
kubectl apply -f k8s/hybrid/app.yaml
kubectl get pods -l app=breach-app-hybrid -w      # wait for 2 × 1/1 Running, then Ctrl+C
```

### 4. Open it

```powershell
kubectl port-forward svc/breach-app-hybrid 8082:80
```

Open `http://localhost:8082`. Port 8082 avoids a clash with Stage 3 on 8080.

## Proving the data lives on the VM

1. On the VM, read the counters:
   ```bash
   sudo -u postgres psql -d breachdb -c "select * from stats;"
   ```
2. Check a password on `localhost:8082` (for example `123456`).
3. Run the query on the VM again. The "found" counter went up, so the Pods on Kubernetes are writing to the VM's database.
4. Delete both app Pods:
   ```powershell
   kubectl delete pods -l app=breach-app-hybrid
   ```
   Two new Pods appear and become ready. Restart the port-forward if needed. The counters on the page are unchanged, because the data was never in the Pods.

## Measurements

| Measure | Result | How |
|---|---|---|
| Time to start | 7 s (Pod created 17:31:41, ready 17:31:48 UTC) | Creation and Ready timestamps of a replacement Pod: `kubectl get pod <name> -o jsonpath="{.metadata.creationTimestamp}  {.status.conditions[?(@.type=='Ready')].lastTransitionTime}"`. About 5 s of this is the readiness probe's `initialDelaySeconds`. Single run. |
| App memory, idle | 56 Mi per Pod (2 Pods) | `kubectl top pods -l app=breach-app-hybrid` |
| Database memory | 125.9 MB (peak 133.5 MB) | `systemctl status postgresql@18-main` on the VM. Higher than Stage 1's 98.6 MB, likely because each worker in each Pod keeps its own connection (not proven). |
| Disk | No new disk | Reuses the app image (177 MB) and the VM's database (223 MB). |
| App crashes or Pod deleted | Pod replaced automatically, data unchanged | Shown above. |
| Four copies | One command, 4 Pods ready in 18 s or less | `kubectl scale deployment breach-app-hybrid --replicas=4`, then back to 2. The 18 s is the Pods' age when checked, so it is an upper bound. |

## Trade-offs and troubleshooting

- **The app depends on the VM and the network.** If the VM is off, the Pods stay running but cannot reach the data.
- **The VM's IP can change after a reboot** (VMware NAT uses DHCP). Check it with `ip -4 addr show eth0`. If it changed, update `DB_HOST` in `app.yaml` and run `kubectl apply -f k8s/hybrid/app.yaml` again.
- **Pods not ready / "Database not reachable":** run the `pgtest` command from step 2. If it fails, check `listen_addresses`, the `pg_hba.conf` line, and that PostgreSQL was restarted.
- **Password errors:** the Secret must hold the same password as the VM's `appuser`. To change it: `kubectl delete secret breach-vm-secret`, create it again, then `kubectl rollout restart deployment breach-app-hybrid`.

## Clean up

```powershell
kubectl delete -f k8s/hybrid/app.yaml
kubectl delete secret breach-vm-secret
```

The data on the VM is not affected.
