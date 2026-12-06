# Measurements (Stages 1 to 3)

Hybrid (Stage 4) is still to be measured.

## Where each number was taken

| Model | Environment |
|---|---|
| VM | Kali guest on VMware, 4 GB RAM, 4 CPUs |
| Containers | Docker inside the same Kali VM |
| Kubernetes | minikube (Docker driver) on the Windows laptop |

The Kubernetes numbers come from a different machine than the VM and container numbers, so absolute values are not directly comparable. The cluster also ran unrelated lab workloads at the time.

## Table 7

| Measure | VM | Containers | Kubernetes | Hybrid |
|---|---|---|---|---|
| Time to start | 1.02 s | 2.44 s | about 17 s (Pod replaced) | TBD |
| Disk used | DB 223 MB, data dir 633 MB | image 177 MB, volume 676.7 MB | not measured | TBD |
| Idle memory | app 59 MB, DB 99 MB | app 49 MiB, DB 74 MiB | app 56 to 57 Mi, DB 269 Mi | TBD |
| App stopped or crashed | stop stays down (502); crash restarted by systemd | `docker kill` stays down; crash restarted if a policy is set | Pod replaced automatically | TBD |
| Run four copies | not tested | not tested | one command (`kubectl scale`) | TBD |

## Notes on method

- **Start-up time** is measured with the restart inside the timer:
  `time (sudo systemctl restart breach; until curl -s http://127.0.0.1:8000/stats > /dev/null; do sleep 0.2; done)`
  and the same for `docker restart breach-app`. Earlier runs that timed only the wait after the restart had returned were discarded, because they left out the stop and start time.
- Each start-up figure is a single run. Repeat it three times and average if time allows.
- **Database size on the VM** comes from `pg_database_size` (223 MB). The 633 MB figure is the whole PostgreSQL data directory (`du -sh /var/lib/postgresql`), which is the like-for-like comparison with the 676.7 MB Docker volume.
- The Kubernetes database showed higher memory (269 Mi) because it was measured soon after loading 1M rows, while PostgreSQL still had them cached.
- The VM's memory figure for the whole machine includes the Kali operating system, which is the main cost of the VM model.

## Evidence checklist

- VM: browser, `/stats`, `systemctl status nginx breach`, `free -m`, `df -h /`, stop and crash tests
- Containers: volume test before and after, `docker stats`, `docker images`
- Kubernetes: self-healing (before, watch, after), scale to 4, scale back to 2, `kubectl top pods`
