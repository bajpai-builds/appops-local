# AppOps Local (`v0.1.0`) — Monitor. Test. Understand. Improve.

**A free, zero-subscription, local-first application monitoring, testing, and observability platform for developers.**

> **Release Status (`v0.1.0` — Initial Public MVP):** Tested end-to-end on Windows 11 (`py -3.12` CPython, Docker Desktop, PowerShell). Linux/macOS launcher ([appops.sh](appops.sh)) and multi-language SDK snippets are provided as adapters and have not yet been natively executed on Linux or macOS hosts.

## What Problem It Solves

Developers running local APIs, Docker Compose stacks, or websites often skip monitoring, alerting, and load testing because SaaS tools require accounts, billing, or public endpoints, while hand-wiring Prometheus, Grafana, Alertmanager, Loki, Tempo, and k6 takes hours. **AppOps Local** gives you a single CLI (`appops`), a localhost-only Control UI (`127.0.0.1:8085`), and modular Docker Compose profiles so you can point at any URL or local service in minutes.

## Architecture Overview

```text
[appops CLI / Control UI :8085]  <--reads-->  [appops.yaml + .env (secrets excluded from Git)]
         |
         v generates .appops/
+------------------------------------------------------------------------------+
| Docker Bridge Network (appops-local_appops-net, all host ports 127.0.0.1)    |
|  Profile basic (default): Blackbox Exporter -> Prometheus -> Alertmanager -> Grafana
|  Profile logs (optional): Grafana Alloy (explicit file mounts) -> Loki
|  Profile tracing (optional): OTel Collector (:4318 OTLP HTTP) -> Tempo
|  Profile testing (on-demand): grafana/k6:2.4.0 (bounded VU/duration load profiles)
+------------------------------------------------------------------------------+
```

## Quick Start (Windows 11 PowerShell)

```powershell
# 1. Clone and enter the repository
git clone https://github.com/<your-account>/appops-local.git
cd appops-local

# 2. Create a virtual environment and install dependencies + CLI
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app\requirements.txt -r tests\requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .

# 3. Check prerequisites, RAM/disk, Docker Desktop, and local ports
.\appops.ps1 doctor

# 4. Initialize URL-only monitoring against the included static demo (Terminal 1)
py -3.12 -m http.server 8092 --bind 127.0.0.1 --directory examples\static-website

# 5. Configure, start monitoring, run checks, and open Control UI (Terminal 2)
.\appops.ps1 init --non-interactive --project my-lab --name static-site --type website --mode url --scope local --url http://127.0.0.1:8092 --health-path /index.html
.\appops.ps1 up
.\appops.ps1 test --app static-site --type all
.\appops.ps1 ui
```

Open `http://127.0.0.1:8085/` (Control UI) and `http://127.0.0.1:3000/d/appops-overview` (Grafana OSS; admin password auto-generated into local `.env`). Stop AppOps anytime with `.\appops.ps1 down` without stopping your app. *(Linux/macOS equivalent wrapper [appops.sh](appops.sh) is included; untested on Linux/macOS.)*

## Connection Modes & Supported Integrations

| Mode / Language | Status | How It Connects |
| :--- | :--- | :--- |
| **Mode 1 — URL-Only (`website`, HTTP/HTTPS)** | **Verified (Windows 11)** | Zero code changes via Blackbox Exporter (`examples/static-website/`). |
| **Mode 2 — Local / Docker (`flask`, Compose, `kind`)** | **Verified (Windows 11)** | `host.docker.internal` + non-invasive Compose override (`integrations/docker-compose/`). |
| **Mode 3 — OpenTelemetry (Python Flask)** | **Verified (Windows 11)** | OTLP HTTP to Collector -> Tempo (`advanced/app/`, `integrations/python/`). |
| **Node.js, Java, `.NET`, Go, PHP** | **Adapter Guides / Untested** | Copyable `integrations/` guides & sample (`examples/node-demo/`). |

## Security, Privacy & Resource Footprint

- **Localhost-Only & SSRF Guarded:** Ports bind to `127.0.0.1`; no `docker.sock` mount; probes enforce HTTP(S), pre-connect DNS checks, cloud metadata blocking (`169.254.0.0/16`), `local` vs `public` scoping, redirect validation, and cross-host header stripping. See [SECURITY_MODEL.md](SECURITY_MODEL.md) and [SECURITY.md](SECURITY.md).
- **Secret Protection:** `.env` holds local random credentials and is git-ignored; `appops.yaml` rejects plaintext `password`/`token`/`secret` keys; reports redact `${ENV_VAR}` values.
- **Hardware Profiles:** Basic URL monitoring fits `8 GB` RAM (`~700 MB` container memory limits); `recommended-16gb` enables logs + tracing; `kind` Kubernetes + Velero/MinIO run sequentially. See [RESOURCE_GUIDE.md](RESOURCE_GUIDE.md).
- **Known Limitations & Roadmap:** Not a production multi-tenant SLA platform; no Windows/macOS cross-host native test yet; Playwright browser suite runs only when Playwright/Chromium is installed (`SKIP` otherwise); roadmap covers tested Node/Java CI examples and Linux/macOS verification. See [CHANGELOG.md](CHANGELOG.md) and [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## Product & Reference Documentation Index

| Documentation | Purpose |
| :--- | :--- |
| [PRODUCT_OVERVIEW.md](PRODUCT_OVERVIEW.md) | Vision, connection modes, and CLI subcommands |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Component flow, Compose profiles, and trade-offs |
| [QUICKSTART.md](QUICKSTART.md) | Step-by-step first-run onboarding guide |
| [APPLICATION_INTEGRATION.md](APPLICATION_INTEGRATION.md) | URL-only, local/Docker, and OTel integration modes |
| [DOCKER_INTEGRATION.md](DOCKER_INTEGRATION.md) | Safe `host.docker.internal` & Compose overrides |
| [OPENTELEMETRY_GUIDE.md](OPENTELEMETRY_GUIDE.md) | Python, Node.js, Java, `.NET`, Go adapters |
| [SECURITY_MODEL.md](SECURITY_MODEL.md) & [SECURITY.md](SECURITY.md) | SSRF protections, secret redaction, disclosure policy |
| [TESTING_GUIDE.md](TESTING_GUIDE.md) | Smoke, functional, browser, and bounded k6 load tests |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Common Windows 11 & Docker Desktop networking fixes |
| [RESOURCE_GUIDE.md](RESOURCE_GUIDE.md) | Hardware planning profiles (`8GB` / `16GB` / `32GB`) |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Extension patterns and local validation workflow |
| [CHANGELOG.md](CHANGELOG.md) | Release history (`v0.1.0`) |
| [LICENSE](LICENSE) & [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | MIT repository license and third-party OSS notices (incl. AGPL tools) |

## Evidence & Preserved Reference Labs

Sanitized CLI, container inspection, incident drill, Kubernetes, and Velero outputs are stored in [evidence/](evidence/) and [advanced/evidence/](advanced/evidence/) (text/JSON command captures rather than binary PNG images). For security scan methodology and base-image vs. app CVE breakdowns, see [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md) and [advanced/security-reports/](advanced/security-reports/).

---

# Reference Lab: Cloud Incident Response & Observability Lab

**A complete, zero-subscription, local portfolio project | Start-to-finish implementation guide**

> Status: Core Docker Compose stack, reliability/security tests, controlled incident drill (`DEMO-001`), and optional `kind` + `Velero/MinIO` exercises have been executed and verified locally on Windows 11. See [docs/PROJECT_TEST_REPORT.md](docs/PROJECT_TEST_REPORT.md), [docs/SECURITY_REVIEW.md](docs/SECURITY_REVIEW.md), and [docs/INCIDENT_REPORT_DEMO-001.md](docs/INCIDENT_REPORT_DEMO-001.md) for actual measured results and documented limitations.

## 0. Project goal and what counts as finished

Build a fictional web service, monitor its availability, create an alert when it fails, investigate using metrics and logs, restore the service safely, write an incident report, and prepare a sanitized GitHub portfolio repository. The **core project** is finished when all acceptance checks in section 11 pass. The Kubernetes and Velero tracks are **optional extensions**, validated separately.

**What it proves:** HTTP health checks, synthetic monitoring, Prometheus instrumentation, alert thresholds, Grafana visualization, incident triage, runbooks, escalation decisions, container/API hardening, evidence capture, and post-incident analysis. It is modeled on generic cloud operations, not any employer's infrastructure.

**What it does not claim:** a real Catchpoint deployment, real PagerDuty integration, production SRE ownership, a live cloud environment, or a customer incident. A local synthetic Python probe and local Prometheus Alertmanager are free substitutes.

### Zero-cost rules

- Use **your own laptop** and personal accounts only; never install on a company-managed laptop without permission.
- No Azure/AWS/GCP resources, paid Kubernetes cluster, credit card, SMS, domain, or commercial alerting subscription.
- Docker Desktop is free for **personal use**, education, noncommercial open-source work, and qualifying small businesses, but requires paid licensing for certain larger-organization professional uses. Check https://docs.docker.com/subscription-billing/desktop-license/.
- Prometheus, Alertmanager, Grafana OSS, Python, Flask, kind, MinIO, and Velero are available under open-source licenses.

## 1. Architecture and data flow

1. A Python Flask demo app (`app`) exposes `/health` (HTTP 200 normally; HTTP 503 when deliberately failed) and `/metrics` (Prometheus format). Simulation endpoints (`/simulate/fail`, `/simulate/slow`) require a secret `X-Sim-Token` header configured via `.env`.
2. A separate synthetic probe (`synthetic`) requests `http://app:8000/health` every **5 seconds**, exports `synthetic_url_up` (1 or 0), duration, and failure count on internal port `9101` (not published on the host).
3. Prometheus scrapes app and probe metrics every **5 seconds** and evaluates alert rules every **5 seconds**.
4. `SyntheticURLDown` becomes pending on failed probes, then fires after **20 seconds** continuously failing. `DemoAppMetricsUnavailable` fires if app metrics scraping fails for **30 seconds**.
5. Alertmanager receives the firing alert. Its receiver is **local-only**: no email, phone, PagerDuty, or Slack notification is configured.
6. Grafana visualizes availability, probe duration, 503 counts, and Prometheus target health.
7. You use [docs/RUNBOOK.md](docs/RUNBOOK.md) to investigate, restore the **demo-only failure flag**, verify recovery, and document the incident timeline.

### Three-layer health distinction

Understanding the difference between these three signals is essential in Cloud Operations and SRE:

1. **Docker container liveness (`HEALTHCHECK` -> `/metrics`):** Verifies the Flask/Gunicorn process inside the `app` container is running and answering HTTP requests. During a simulated `/health` outage, `/metrics` continues returning HTTP 200 so Docker does not misreport the container process as dead.
2. **Synthetic application availability (`synthetic` -> `/health` -> `synthetic_url_up`):** Tests whether the service endpoint behaves properly for callers. When the failure flag is enabled, `/health` returns HTTP 503 and `synthetic_url_up` drops to `0`.
3. **Prometheus scrape health (`up{job="demo-app"}`):** Indicates whether Prometheus itself could scrape `/metrics`. During a `/health` 503 outage, `up{job="demo-app"}` stays `1` while `synthetic_url_up` is `0`.

### Project folder map

```text
cloud-incident-lab/
  README.md
  compose.yaml
  .env.example                      <-- blank credential template (safe for Git)
  .gitignore
  app/
    app.py                          <-- demo Flask service (auth + input validation)
    requirements.txt                <-- pinned runtime direct + transitive dependencies
    Dockerfile
  synthetic/
    probe.py                        <-- independent synthetic check
    requirements.txt                <-- pinned runtime dependency
    Dockerfile
  monitoring/
    prometheus/prometheus.yml
    prometheus/alerts.yml
    alertmanager/alertmanager.yml
    grafana/provisioning/datasources/datasource.yml
    grafana/provisioning/dashboards/provider.yml
    grafana/dashboards/incident-lab.json
  tests/
    requirements-dev.txt            <-- pinned dev-only dependency (PyYAML)
    test_app.py
    test_probe.py
    validate_configs.py
  docs/
    RUNBOOK.md
    INCIDENT_REPORT_TEMPLATE.md
    INCIDENT_REPORT_DEMO-001.md
    IMPLEMENTATION_PLAN.md
    PROJECT_TEST_REPORT.md
    SECURITY_REVIEW.md
    LEARNING_GUIDE.md
  evidence/                         <-- sanitized test & incident evidence
  k8s/                              <-- optional local Kubernetes extension
```

## 2. Prerequisites and local secrets setup

### Hardware & software

- Core Docker Compose phase: suggested **8 GB RAM**, **2 CPU cores**, **5 GB free disk**.
- Optional `kind` + Velero/MinIO extensions: suggested **16 GB RAM**, **4 CPU cores**, **10+ GB free disk** (stop Compose first if RAM is constrained).
- Tools: Docker Desktop (or Docker Engine + Compose v2), Python 3.12 (`py -3.12` on Windows), Git.

### Check tools and ports (Windows PowerShell)

```powershell
docker --version
docker compose version
docker info
py -3.12 --version
Get-NetTCPConnection -LocalPort 8000,3000,9090,9093 -ErrorAction SilentlyContinue
```

This project binds ports **8000, 3000, 9090, 9093** to `127.0.0.1` only.

### Configure local `.env` safely (never commit or print)

Copy `.env.example` to `.env` and populate two strong random 64-character hex credentials without printing them to terminal history or logs:

- **Windows PowerShell (`py -3.12`):**
  ```powershell
  if (-not (Test-Path .env)) {
    @'
  import os, secrets
  p, t = secrets.token_hex(32), secrets.token_hex(32)
  fd = os.open('.env', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
  with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
      f.write(f'GF_SECURITY_ADMIN_PASSWORD={p}\nSIMULATE_TOKEN={t}\n')
  '@ | py -3.12 -
  }
  ```
- **Security limitation of `.env` & Windows permissions:**
  - `.env` is excluded by `.gitignore` so secrets are not accidentally published to GitHub, and secrets are not baked into Docker image layers.
  - However, Docker Compose injects `.env` variables into container environments (`docker inspect <container>` can read them), so `.env` does **not** protect secrets from users or tools with Docker daemon privileges.
  - On Windows NTFS, `os.open(..., 0o600)` does **not** enforce private POSIX-style file permissions; NTFS inherits parent folder ACLs (inspectable with `Get-Acl .env`).

## 3. Run unit tests and launch the baseline environment

### Local Python `.venv` tests (Windows PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r app\requirements.txt -r tests\requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests\validate_configs.py
```

### Validate Compose & start the 5 core services

Use `docker compose config --quiet` (avoid bare `docker compose config`, which prints interpolated `.env` secrets to stdout):

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

**Local endpoints**:

| Component | URL | Expected |
| --- | --- | --- |
| App health | http://localhost:8000/health | `{"status":"ok"}` and HTTP 200 |
| App metrics | http://localhost:8000/metrics | Prometheus metrics text |
| Prometheus targets | http://localhost:9090/targets | `demo-app` and `synthetic-probe` UP |
| Prometheus alerts | http://localhost:9090/alerts | No firing alerts at baseline |
| Alertmanager | http://localhost:9093 | Empty alert list at baseline |
| Grafana | http://localhost:3000 | Login (`admin` + password from `.env`) & provisioned dashboard |

### Baseline checks

- **Windows PowerShell:**
  ```powershell
  curl.exe -i http://localhost:8000/health
  curl.exe -s http://localhost:8000/metrics | Select-Object -First 15
  Invoke-RestMethod "http://localhost:9090/api/v1/query?query=synthetic_url_up" | ConvertTo-Json -Depth 5
  ```
- **Bash:**
  ```bash
  curl -i http://localhost:8000/health
  curl -s http://localhost:8000/metrics | head -n 15
  curl -s 'http://localhost:9090/api/v1/query?query=synthetic_url_up'
  ```

**Gate A:** Do not simulate an incident until all 5 services are healthy, both Prometheus targets are `UP`, `synthetic_url_up = 1`, and Grafana panels display data.

## 4. Understand the application and metrics

Read [app/app.py](app/app.py), [synthetic/probe.py](synthetic/probe.py), [monitoring/prometheus/prometheus.yml](monitoring/prometheus/prometheus.yml), and [monitoring/prometheus/alerts.yml](monitoring/prometheus/alerts.yml).

Try these PromQL queries in Prometheus (`http://localhost:9090`):

```promql
synthetic_url_up
synthetic_probe_duration_seconds
up{job="demo-app"}
sum(demo_http_requests_total{status="503"})
```

**Gate B:** Explain the difference between container liveness (`/metrics`), application availability (`synthetic_url_up`), and metrics scrape health (`up{job="demo-app"}`).

## 5. Controlled incident drill

**Safety:** These URLs point to the fictional local demo only. Load `SIMULATE_TOKEN` silently into memory without printing it.

### 5.1 Trigger a controlled URL outage

- **Windows PowerShell:**
  ```powershell
  $tok = (Select-String -Path .env -Pattern '^SIMULATE_TOKEN=(.+)$').Matches.Groups[1].Value
  Invoke-RestMethod -Method Post -Uri "http://localhost:8000/simulate/fail?enabled=1" -Headers @{ "X-Sim-Token" = $tok }
  curl.exe -i http://localhost:8000/health
  ```
- **Bash:**
  ```bash
  set -a; source .env; set +a
  curl -i -X POST -H "X-Sim-Token: $SIMULATE_TOKEN" 'http://localhost:8000/simulate/fail?enabled=1'
  curl -i http://localhost:8000/health
  ```

### 5.2 Detect and investigate

- After roughly **25-45 seconds**, inspect `SyntheticURLDown` on http://localhost:9090/alerts and http://localhost:9093.
- Confirm `up{job="demo-app"}` remains `1` and `docker compose ps` shows `app` still `healthy` (only `/health` is returning 503).
- Inspect logs: `docker compose logs --tail=50 app synthetic`.

### 5.3 Restore the demo and verify

- **Windows PowerShell:**
  ```powershell
  Invoke-RestMethod -Method Post -Uri "http://localhost:8000/simulate/fail?enabled=0" -Headers @{ "X-Sim-Token" = $tok }
  curl.exe -i http://localhost:8000/health
  ```
- **Bash:**
  ```bash
  curl -i -X POST -H "X-Sim-Token: $SIMULATE_TOKEN" 'http://localhost:8000/simulate/fail?enabled=0'
  curl -i http://localhost:8000/health
  ```

**Gate C:** Record real local timestamps and verified evidence in [docs/INCIDENT_REPORT_DEMO-001.md](docs/INCIDENT_REPORT_DEMO-001.md).

## 6. Reliability and security tests

Test each scenario one at a time, restoring baseline between runs:

| Scenario | Action | Expected observation | Pass criterion |
| --- | --- | --- | --- |
| Healthy baseline | GET `/health` | HTTP 200 | `synthetic_url_up = 1` |
| Unauthenticated simulation | POST `/simulate/fail?enabled=1` without `X-Sim-Token` | HTTP 401 | Flag unchanged |
| Controlled outage | Authenticated POST `/simulate/fail?enabled=1` | HTTP 503 | `SyntheticURLDown` fires |
| Recovery | Authenticated POST `/simulate/fail?enabled=0` | HTTP 200 | Alert resolves |
| Brief outage | Enable then disable before 20s | Possibly pending only | No sustained firing alert |
| Metrics vs app health | During `/health` 503, query `/metrics` | Metrics remain 200 | `up{job="demo-app"}=1` while `synthetic_url_up=0` |
| Delayed endpoint | Authenticated POST `/simulate/slow?seconds=4` | Delayed response on `/simulate/slow` only | `/health` remains fast/200 via threaded Gunicorn |

## 7. Troubleshooting matrix

| Symptom | Likely cause | Safe check | Fix on personal lab only |
| --- | --- | --- | --- |
| `docker` not found or stopped | Docker Desktop not running | `docker info` | Start Docker Desktop |
| `401` on `/simulate/*` | Missing/incorrect `X-Sim-Token` | Verify header passed from `.env` | Re-read `SIMULATE_TOKEN` from `.env` silently |
| `503` on `/simulate/*` | Weak or missing `SIMULATE_TOKEN` | Check `app` logs (`docker compose logs app`) | Ensure `.env` has a valid >=24-char token |
| `compose` fails on variable | Missing `.env` or blank value | `docker compose config --quiet` | Populate `.env` from `.env.example` |
| Port already allocated | Local port conflict | `Get-NetTCPConnection -LocalPort 8000,3000,9090,9093` | Reassign host port in `compose.yaml` |
| Prometheus target DOWN | Wrong hostname or service failure | `http://localhost:9090/targets` | Check `docker compose ps` and logs |
| Alertmanager empty | Alert still pending or `group_wait` | `http://localhost:9090/alerts` | Wait past `for: 20s` + `group_wait: 5s` |

## 8. Optional Kubernetes & Velero extensions (Verified locally)

Both optional extensions were verified inside a disposable single-node `kind` cluster named `incident-lab` (`kind v0.33.0`, `kindest/node:v1.37.0`) after stopping the core Compose stack:

- **Kubernetes deployment ([k8s/namespace.yaml](k8s/namespace.yaml), [k8s/app.yaml](k8s/app.yaml)):** Deployed `incident-lab-app` with `runAsNonRoot: true`, `runAsUser: 65534`, `readOnlyRootFilesystem: true` + `/tmp` `emptyDir`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `readinessProbe` (`/health`), and `livenessProbe` (`/metrics`). Verified via `kubectl port-forward` (`/health` HTTP `200`, `/metrics` HTTP `200`) and pod self-healing after deletion. Evidence: [evidence/06-kubernetes-kind.txt](evidence/06-kubernetes-kind.txt).
- **Velero + MinIO evaluation ([k8s/velero-demo-workload.yaml](k8s/velero-demo-workload.yaml)):** Installed `Velero v1.18.5` with `velero-plugin-for-aws:v1.14.5` and MinIO (`bitnamilegacy/minio:latest` using disposable evaluation credentials in git-ignored `tools/`). Backed up disposable namespace `velero-demo-ns` (`velero-demo-backup-01`, `Completed`), deleted the namespace (`NotFound`), and verified restore (`velero-demo-restore-01`, `Completed`) restored `demo-web` (`1/1 Running`) and `demo-config` data. Evidence: [evidence/07-velero-backup-restore.txt](evidence/07-velero-backup-restore.txt).

## 9. Final acceptance checklist (required for core project)

- [x] All five Compose services are running on a personal machine (verified in Phases 3–7; stopped via `docker compose down` before running `kind` to preserve host RAM).
- [x] `/health` returns HTTP 200 at baseline.
- [x] Prometheus has two healthy scrape targets (`demo-app` and `synthetic-probe`).
- [x] `synthetic_url_up` reads `1` at baseline.
- [x] Grafana datasource and dashboard (`cloud-incident-lab`) query live Prometheus data (verified via Grafana API; interactive browser PNG screenshots not generated).
- [x] Demo failure produces HTTP 503 and synthetic metric `0`.
- [x] `SyntheticURLDown` fires in Prometheus and appears in Alertmanager.
- [x] Runbook followed; investigation recorded with real local timestamps.
- [x] Demo restoration returns HTTP 200 and resolves the alert.
- [x] Incident report ([docs/INCIDENT_REPORT_DEMO-001.md](docs/INCIDENT_REPORT_DEMO-001.md)) has verified evidence, not invented figures.
- [x] Repository has no real credentials, internal information, or customer data.
- [x] README accurately distinguishes implemented core work from optional phases.

**Honest LinkedIn / Portfolio Project Description:**
> Built and tested a local Cloud Incident Response & Observability Lab using Docker Compose, Python (Flask + Gunicorn `gthread`), Prometheus, Alertmanager, and Grafana, with optional `kind` Kubernetes and `Velero` + `MinIO` backup/restore exercises. Hardened simulation endpoints with constant-time `X-Sim-Token` authentication, non-root read-only containers, and localhost-only port bindings; executed a controlled HTTP 503 outage and runbook recovery drill; and documented measured timelines, security trade-offs, and test evidence.

## 10. Stop and clean up (personal lab only)

```powershell
docker compose down
```

This stops and removes **only** containers and the project network created by this Compose file (`app`, `synthetic`, `prometheus`, `alertmanager`, `grafana`). Source files, `.env`, `.backups/`, and `evidence/` remain untouched.
