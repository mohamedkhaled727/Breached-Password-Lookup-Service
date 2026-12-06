# The Project Explained from Zero

This document explains the whole project in plain language, for someone who knows nothing about cloud computing. For the technical commands, see the main `README.md`.

## 1. What is this project?

It is a course project for CET 322 Introduction to Cloud Computing.

We built a small website that answers one question: **"Has this password been leaked in a data breach?"**

A user types a password, and the site says "found in the breach list" or "not found". The website never saves the password. It only compares a scrambled version of it (a hash) with a list of scrambled leaked passwords.

But the website is not the real point. The real goal of the course project is to take **the same website** and run it **four different ways**, then compare how each way behaves. We learn how modern cloud systems are built by trying each approach ourselves.

## 2. The website itself

The website has two parts that talk to each other:

1. **The web app** (written in Python with Flask). It shows the page, takes the password, and does the check.
2. **The database** (PostgreSQL). It stores about one million scrambled leaked passwords and two counters ("found" and "not found") that go up each time someone checks a password.

**What is a hash?** A hash is a one-way scramble. The password `123456` always becomes the same long string of letters and numbers (we use SHA-256), but you cannot turn that string back into the password. We store only hashes, so even our database does not contain readable passwords.

**Where did the leaked passwords come from?** From RockYou, a well-known public list of leaked passwords that comes with Kali Linux. We use the first 1,000,000 lines. The list itself is not stored in the repository.

## 3. The four ways to run it

Think of running a website like running a shop. There are four ways to set up the shop.

### Way 1: A virtual machine (VM)

A **virtual machine** is a whole computer simulated inside your real computer. It has its own operating system (we used Kali Linux), its own disk and its own memory. A program called a hypervisor (we used VMware) creates and manages it.

We installed everything inside the VM by hand: the database, the app, and a web server. It works, but it is heavy, because the VM carries a complete operating system.

Shop comparison: renting a whole separate building for your shop.

### Way 2: Containers (Docker)

A **container** is a lightweight box that holds one program and everything it needs. Containers share the host computer's operating system, so they are much smaller and quicker than VMs.

We made one container for the app and one for the database, put them on the same private network, and stored the database files in a **volume** (a storage area outside the container). If you delete the database container and start a new one, the volume still holds the data.

Shop comparison: a shipping container with your shop inside, which you can move anywhere.

### Way 3: Kubernetes

**Kubernetes** is a system that manages many containers for you. You tell it what you want ("run 2 copies of my app") and it makes that happen and keeps it that way.

- If a copy crashes or is deleted, Kubernetes **replaces it automatically** (self-healing).
- With one command, you can go from 2 copies to 4 (scaling).
- A **Service** is one stable address that sends visitors to whichever copy is available.

We ran it on a small local Kubernetes cluster called minikube.

Shop comparison: a manager who makes sure there are always two cashiers, replaces one who goes missing, and hires two more when it gets busy.

### Way 4: Hybrid (planned for phase 2)

The hybrid combines all three. The database stays on the VM (a stable place for data), while the app runs as containers managed by Kubernetes (easy to replace and scale). The app finds the database through the VM's IP address.

This is how many real systems work: important data on a stable server, and the app on flexible containers.

## 4. The pieces we used, in plain words

| Name | What it is |
|---|---|
| Flask | A Python tool for building websites. It is our app. |
| Gunicorn | The program that runs the Flask app properly, with several workers handling requests at once. |
| Nginx | A web server that sits in front and passes requests to Gunicorn. Used on the VM. |
| PostgreSQL | The database that stores the hashes and the counters. |
| Docker | The tool that builds and runs containers. |
| Image | The recipe or blueprint of a container. A container is a running copy of an image. |
| Volume | A storage area that keeps data even when a container is deleted. |
| minikube | A small Kubernetes cluster that runs on one laptop. |
| Pod | The smallest unit in Kubernetes, one running container (or a few). |
| Deployment | A Kubernetes object that says "keep N copies of this Pod running". |
| Service | A Kubernetes object that gives the Pods one stable address. |
| Secret | A safe place in Kubernetes to keep the database password. |
| systemd | The Linux tool that starts programs at boot and restarts them if they crash. |

## 5. What we did, step by step

### Stage 1: The VM
1. Created a Kali Linux VM in VMware.
2. Installed Nginx, PostgreSQL and Python.
3. Created the database and loaded one million hashes (999,997 rows after duplicates were removed).
4. Ran the app with Gunicorn as a systemd service, so it starts on its own and restarts after a crash.
5. Put Nginx in front, and opened the site in the laptop browser.

### Stage 2: Containers
1. Wrote a Dockerfile (the recipe) and built the app image (177 MB).
2. Ran the app and the database as two containers on one Docker network.
3. Loaded the same one million hashes.
4. Proved the volume works: deleted the database container, started a new one on the same volume, and the data was still there.

### Stage 3: Kubernetes
1. Started minikube on the Windows laptop and built the app image inside it.
2. Wrote YAML files describing the database (one Pod) and the app (2 replicas plus a Service).
3. Loaded the data into the cluster's database.
4. Self-healing: deleted one app Pod, and Kubernetes made a new one within seconds. The site stayed up.
5. Scaling: one command took the app from 2 to 4 Pods in about 17 seconds.

## 6. Problems we hit (and what they taught us)

- **Package errors on the VM.** The package list was out of date, so downloads failed with 404 errors. Updating the list fixed it.
- **GitHub token rejected.** A token without the right permissions blocked cloning. We switched to an SSH deploy key.
- **Database password mismatch.** The app could not log in because the password in the app did not match the database. We reset it.
- **No network in the VM.** The VMware NAT service on Windows was disabled and crashed on start. Restoring VMware's network defaults and starting the service fixed it.
- **Refresh inflated the counters.** Refreshing the page re-sent the form and counted again. We fixed it so refreshing no longer re-runs the check.
- **Start-up race.** With two Gunicorn workers on an empty database, both tried to create the tables at the same moment and one crashed. We fixed it with a database lock. This matters on Kubernetes too, where several copies start together.
- **Timing mistakes.** Some early start-up timings measured the wrong thing, so we discarded them and measured again with the restart inside the timer.

## 7. What we measured

The point of the comparison is to see real differences.

| Measure | VM | Containers | Kubernetes |
|---|---|---|---|
| Time to start | 1.02 s | 2.44 s | about 17 s (replacing a Pod) |
| App memory when idle | 59 MB | 49 MiB | 56 to 57 MiB per Pod |
| Database memory when idle | 99 MB | 74 MiB | 269 MiB |
| If the app crashes | systemd restarts it | restarts only if a restart policy is set | replaced automatically |
| If the app is stopped by hand | stays down | stays down | the Deployment brings it back |
| Run four copies | not tested | not tested | one command |

Notes: the VM and container numbers were taken inside the Kali VM, and the Kubernetes numbers on the Windows laptop, so they are not directly comparable. Start-up times are single runs. See `measurements/results.md` for details.

**What the comparison shows, in short:**
- A VM carries a whole operating system, so it is the heaviest.
- Containers are lighter and start fast, but need configuration to recover from crashes.
- Kubernetes takes longer to start things, but heals and scales on its own, which is the point of using it.

## 8. How to try it yourself

The full commands are in the main `README.md`, `vm/INSTALL.md` and `docker/README.md`. In short:

1. **VM:** follow `vm/INSTALL.md`, then open `http://<vm-ip>`.
2. **Containers:** follow `docker/README.md`, then open `http://<vm-ip>:8081`.
3. **Kubernetes:** apply the files in `k8s/` and run `kubectl port-forward svc/breach-app 8080:80`, then open `http://localhost:8080`.

Useful pages: the main page `/` and the counters at `/stats`.

## 9. Project status

- Stage 1 (VM): done
- Stage 2 (Containers): done
- Stage 3 (Kubernetes): done
- Stage 4 (Hybrid): planned for the next phase

## 10. Rules we followed

- The password a user types is never stored or logged.
- Only openly published data is used. No real personal records.
- No real passwords or keys are committed to the repository.
- All experiments ran on machines owned by the team.
- An AI assistant helped write and debug code and documents, and this is declared in the report.

## 11. Files in the repository

```
README.md             Main technical README
app/                  The Flask app and the password loader
vm/INSTALL.md         Stage 1 steps
docker/               Dockerfile and Stage 2 notes
k8s/                  Kubernetes YAML files
measurements/         Numbers from all stages
docs/                 This explanation and other documents
```
