# Stage 3: Kubernetes (minikube)

The app and the database both run on a Kubernetes cluster: minikube with the Docker driver on the Windows laptop. The app runs as **2 replicas** behind a Service. The database runs as **1 replica** with a PersistentVolumeClaim, so its data survives Pod restarts.


## Architecture

```
 Laptop (Windows) · minikube
 ┌──────────────────────────────────────────────────────────────┐
 │                                                              │
 │  Service breach-app (NodePort, port 80)                      │
 │        │   spreads requests over ready Pods                  │
 │        ▼                                                     │
 │  app Pod ─ app Pod        Deployment breach-app, 2 replicas  │
 │        │                                                     │
 │        ▼   DB_HOST = breach-db                               │
 │  Service breach-db (ClusterIP, port 5432)                    │
 │        │                                                     │
 │        ▼                                                     │
 │  database Pod  ── PersistentVolumeClaim (data on disk)       │
 │                                                              │
 │  Secret breach-secret (DB_PASSWORD)                          │
 └──────────────────────────────────────────────────────────────┘
```

| Object | File | Purpose |
|---|---|---|
| Deployment `breach-app` | `app.yaml` | 2 replicas of the app image. Readiness probe on `/stats` (first check after 5 s, then every 5 s), so traffic only goes to Pods that answer. |
| Service `breach-app` | `app.yaml` | NodePort Service, port 80 → container port 8000. One stable address for all app Pods. |
| Deployment `breach-db` | `postgres.yaml` | One PostgreSQL Pod (`postgres:17`). |
| PersistentVolumeClaim | `postgres.yaml` | Keeps the database files when the database Pod is replaced. |
| Service `breach-db` | `postgres.yaml` | ClusterIP Service, reachable only inside the cluster. The app finds the database by this name. |
| Secret `breach-secret` | created from the command line | Holds `DB_PASSWORD`, so the password is never in a file or in this repository. |

The app image is the same one used in Stage 2, and the app code is unchanged. Only `DB_HOST` differs.

## Steps

Run from the repository root in PowerShell.

### 1. Start the cluster and build the image inside it

```powershell
minikube start --driver=docker --memory=3072 --cpus=2
minikube image build -t breach-app -f docker/Dockerfile .
```

The image is built inside minikube, so `app.yaml` uses `imagePullPolicy: Never` (no registry needed).

### 2. Secret and database

```powershell
kubectl create secret generic breach-secret --from-literal=DB_PASSWORD=abc12345
kubectl apply -f k8s/postgres.yaml
kubectl get pods -l app=breach-db -w          # wait for 1/1 Running, then Ctrl+C
```

### 3. App

```powershell
kubectl apply -f k8s/app.yaml
kubectl get pods -l app=breach-app -w         # wait for 2 × 1/1 Running, then Ctrl+C
```

### 4. Load the data

The same first 1,000,000 lines of RockYou used in every stage. Copy the 1M-line file (`rock1m.txt`) to the laptop first. Then, from the folder that holds it:

```powershell
$pod = kubectl get pod -l app=breach-app -o jsonpath="{.items[0].metadata.name}"
kubectl cp rock1m.txt ${pod}:/tmp/rock1m.txt
kubectl exec $pod -- python load_passwords.py /tmp/rock1m.txt 1000000
```

Expected: `rows in breached: 999997`.

Use a **relative path** for `kubectl cp`. A path like `C:\...` fails, because kubectl reads the `C:` as `pod:path`.

### 5. Open it

```powershell
kubectl port-forward svc/breach-app 8080:80
```

Open `http://localhost:8080`. `123456` must say "found"; a random string, "not found".

## Self-healing (graded demo)

The TA picks which Pod to delete.

```powershell
kubectl get pods -l app=breach-app
kubectl delete pod <pod-name>
kubectl get pods -l app=breach-app -w
```

The Deployment wants 2 replicas. Its **ReplicaSet** sees only 1, so it creates a replacement straight away. The site keeps working throughout, because the Service sends requests to the remaining ready Pod.

Result: the replacement was ready (1/1) after about 17 s, read by watching the screen.

## Scaling (graded demo)

```powershell
kubectl scale deployment breach-app --replicas=4
kubectl get pods -l app=breach-app -w
kubectl scale deployment breach-app --replicas=2
```

Result: 4 ready Pods in about 17 s, then scaled back to 2. One command, compared with cloning a whole VM or starting four containers by hand.

Always use `-l app=breach-app` when listing Pods. The cluster may also contain unrelated lab workloads.

## Measurements

| Measure | Result | How |
|---|---|---|
| Time to start | about 17 s (Pod deleted → replacement 1/1) | Watched `kubectl get pods -w`. Single run, read by eye. For an exact figure use the Pod's timestamps: `kubectl get pod <name> -o jsonpath="{.metadata.creationTimestamp}  {.status.conditions[?(@.type=='Ready')].lastTransitionTime}"` (this gave 7 s for the hybrid). About 5 s of any figure is the readiness probe's initial delay. |
| App memory, idle | 56 Mi and 57 Mi (2 Pods) | `kubectl top pods` |
| Database memory | 269 Mi | `kubectl top pods`, measured soon after loading 1M rows, while PostgreSQL still had them cached. |
| Database disk | data folder 614 MB; database 223 MB | `kubectl exec deploy/breach-db -- du -sh /var/lib/postgresql/data` (PGDATA is `/var/lib/postgresql/data/pgdata`) and `pg_database_size('breachdb')`. The database is the same size as on the VM. |
| App crashes or Pod deleted | Pod replaced automatically | See self-healing above. |
| Four copies | One command, 4 Pods ready in about 17 s | See scaling above. |

These numbers come from the laptop, while the VM and Docker numbers come from the Kali VM, so they are not directly comparable.

## Troubleshooting

- **App Pod crashes on first start with `duplicate key ... pg_type_typname_nsp_index`:** two Gunicorn workers (or two replicas) ran `CREATE TABLE` at the same moment on an empty database. Fixed in `app.py` with a PostgreSQL advisory lock in `init_db()`, so only one process sets up the tables. Make sure the image was rebuilt with that version.
- **`ErrImageNeverPull`:** the image was not built inside minikube. Run step 1's `minikube image build` again.
- **Pods stuck at 0/1:** the readiness probe on `/stats` fails until the app can reach the database. Check `kubectl logs <pod>`, the Secret, and that `breach-db` is Running.
- **Wrong password:** `kubectl delete secret breach-secret`, create it again, then `kubectl rollout restart deployment breach-app`.

## Clean up

```powershell
kubectl delete -f k8s/app.yaml
kubectl delete -f k8s/postgres.yaml        # also deletes the claim and its data
kubectl delete secret breach-secret
```

Stage 4 (the hybrid) is in [`hybrid/`](hybrid/README.md).
