# Quickstart Guide — AppOps Local (Windows 11 PowerShell & Unix)

## Prerequisites

- Docker Desktop (running) with Docker Compose v2
- Python 3.12 (`py -3.12` on Windows; `python3` on Linux/macOS)
- ~2 GB free disk space; 8 GB host RAM for `basic` profile (16 GB recommended when enabling `logs` and `tracing`)

## Step 1 — Create Local Virtual Environment & Install AppOps CLI

Windows PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app\requirements.txt -r tests\requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
```

Linux/macOS (`appops.sh`):

```bash
python3 -m venv .venv
./.venv/bin/python -m pip install -r app/requirements.txt -r tests/requirements-dev.txt
./.venv/bin/python -m pip install --no-deps -e .
```

## Step 2 — Run Machine Diagnostics

```powershell
.\appops.ps1 doctor
```

## Step 3 — Initialize & Connect an Application (URL-Only MVP)

Start the included static website example without modifying its HTML:

```powershell
py -3.12 -m http.server 8092 --bind 127.0.0.1 --directory examples\static-website
```

In a second PowerShell window, run the onboarding wizard or initialize directly:

```powershell
.\appops.ps1 init --non-interactive --project my-lab --name static-site `
  --type website --mode url --scope local --url http://127.0.0.1:8092 --health-path /index.html
```

## Step 4 — Start Basic Monitoring & Open Dashboards

```powershell
.\appops.ps1 up
.\appops.ps1 status
.\appops.ps1 dashboard
```

- Grafana Overview: `http://127.0.0.1:3000/d/appops-overview` (admin password generated locally in `.env`)
- Prometheus: `http://127.0.0.1:9090`
- Alertmanager: `http://127.0.0.1:9093`
- Optional Local Control UI: `.\appops.ps1 ui` -> `http://127.0.0.1:8085`

## Step 5 — Run Checks, Reports & Clean Shutdown

```powershell
.\appops.ps1 test --type smoke
.\appops.ps1 load-test --app static-site --profile baseline
.\appops.ps1 report
.\appops.ps1 down
```

Note: Stopping AppOps (`down`) leaves your application running and preserves `appops.yaml` and `.env`.
