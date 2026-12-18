# Measurements (Stages 1 to 4)

## Where each number was taken

| Model | Environment |
|---|---|
| VM | Kali guest on VMware, 4 GB RAM, 4 CPUs |
| Containers | Docker inside the same Kali VM |
| Kubernetes | minikube (Docker driver) on the Windows laptop |
| Hybrid | App on minikube on the Windows laptop; database on the Kali VM (PostgreSQL 18), reached over the VMware NAT network |

The Kubernetes and hybrid app numbers come from a different machine than the VM and container numbers, so absolute values are not directly comparable. The cluster also ran unrelated lab workloads at the time of the Stage 3 measurements. Two of them (`mongo-deployment`, `webapp-deployment`) were still present earlier on the day of the hybrid measurements.

## Table 7

| Measure | VM | Containers | Kubernetes | Hybrid |
|---|---|---|---|---|
| Time to start | 1.02 s | 2.44 s | about 17 s (Pod replaced) | 7 s (Pod created to ready) |
| Disk used | DB 223 MB, data dir 633 MB | image 177 MB, volume 676.7 MB | DB 223 MB, data dir 614 MB | no new disk: reuses the app image (177 MB) and the VM's DB (223 MB) |
| Idle memory | app 59 MB, DB 99 MB | app 49 MiB, DB 74 MiB | app 56 to 57 Mi, DB 269 Mi | app 56 Mi per Pod (2 Pods), DB on VM 126 MB |
| App stopped or crashed | stop stays down (502); crash restarted by systemd | `docker kill` stays down; crash restarted if a policy is set | Pod replaced automatically | Pod replaced automatically; data unchanged because it lives on the VM |
| Run four copies | not run: four clones would each copy the whole VM disk, too much storage for one laptop | 4 × `docker run`, each with its own name and port (steps described, not run) | one command (`kubectl scale`) | one command (`kubectl scale`), 4 Pods ready in 18 s or less |

## Notes on method

- **Start-up time** is measured with the restart inside the timer:
  `time (sudo systemctl restart breach; until curl -s http://127.0.0.1:8000/stats > /dev/null; do sleep 0.2; done)`
  and the same for `docker restart breach-app`. Earlier runs that timed only the wait after the restart had returned were discarded, because they left out the stop and start time.
- Each start-up figure is a single run. Repeat it three times and average if time allows.
- **Database size on the VM** comes from `pg_database_size` (223 MB). The 633 MB figure is the whole PostgreSQL data directory (`du -sh /var/lib/postgresql`), which is the like-for-like comparison with the 676.7 MB Docker volume.
- **Database disk on Kubernetes:** `kubectl exec deploy/breach-db -- du -sh /var/lib/postgresql/data` gave 614 MB (PGDATA is `/var/lib/postgresql/data/pgdata`, inside that folder), and `pg_database_size('breachdb')` gave 223 MB, the same as on the VM. The 614 MB is the like-for-like figure with the VM's 633 MB and Docker's 676.7 MB.
- The Kubernetes database showed higher memory (269 Mi) because it was measured soon after loading 1M rows, while PostgreSQL still had them cached.
- The VM's memory figure for the whole machine includes the Kali operating system, which is the main cost of the VM model.

### Hybrid (Stage 4)

- **Start time:** deleted one hybrid Pod, then read the replacement's creation time and Ready time from Kubernetes:
  `kubectl get pod <pod-name> -o jsonpath="{.metadata.creationTimestamp}  {.status.conditions[?(@.type=='Ready')].lastTransitionTime}"`
  Result: created 17:31:41, ready 17:31:48 (UTC), so 7 s. Single run.
- **The Kubernetes and hybrid start times used different methods.** Stage 3's "about 17 s" was read by watching `kubectl get pods -w`; the hybrid's 7 s comes from exact timestamps. Both run the same image, so the gap is probably the method. Re-measure Stage 3 with the timestamp command to compare fairly.
- About 5 s of both start times is the readiness probe's built-in delay (`initialDelaySeconds: 5`); a Pod cannot count as ready before it.
- **App memory:** `kubectl top pods -l app=breach-app-hybrid` (56 Mi for each of the two Pods).
- **Database memory:** `systemctl status postgresql@18-main` on the VM: 125.9 MB (peak 133.5 MB). This is higher than Stage 1's 98.6 MB. A likely reason, not proven, is that each app worker in each Pod keeps its own connection, and PostgreSQL runs one process per connection.
- **Four copies:** `kubectl scale deployment breach-app-hybrid --replicas=4`. All 4 Pods were 1/1 when checked, with the two new ones 18 s old, so 18 s is an upper bound. Scaled back to 2.
- **Data lives on the VM:** a test Pod in the cluster ran `psql` against the VM's IP and counted 999,997 rows. The `stats` counters read on the VM went up when a password was checked on the hybrid page, and were unchanged after deleting both hybrid Pods.

## Evidence checklist

- VM: browser, `/stats`, `systemctl status nginx breach`, `free -m`, `df -h /`, stop and crash tests
- Containers: volume test before and after, `docker stats`, `docker images`
- Kubernetes: self-healing (before, watch, after), scale to 4, scale back to 2, `kubectl top pods`
- Hybrid: `ss -tlnp` showing PostgreSQL on 0.0.0.0:5432, test Pod counting 999,997 rows, page on `localhost:8082`, `stats` on the VM before and after a check, Pods after deletion, creation and Ready timestamps, `kubectl top pods`, PostgreSQL memory on the VM, scale to 4 and back to 2
