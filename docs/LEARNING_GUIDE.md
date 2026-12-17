# Cloud Incident Response & Observability Learning Guide

## 1. End-to-End Architecture

```text
  [ Host: 127.0.0.1 only ]
     |-- :8000 --> app (Flask + Gunicorn gthread, non-root 65534)
     |-- :9090 --> prometheus (TSDB + PromQL + Alert Rules)
     |-- :9093 --> alertmanager (Local-only alert receiver)
     '-- :3000 --> grafana (Dashboards + Provisioned Datasource)

  [ Isolated Docker Network: observability-net ]
     synthetic (:9101 internal) --(GET http://app:8000/health every 5s)--> app
     prometheus --(scrapes /metrics every 5s)--> app:8000 & synthetic:9101
     prometheus --(sends firing alerts)--> alertmanager:9093
     grafana    --(queries PromQL)--> prometheus:9090
```

## 2. Three Health Signals (Why They Differ)

| Signal | Source | What It Proves | During `/simulate/fail?enabled=1` |
| :--- | :--- | :--- | :--- |
| **Container Liveness** | Docker `HEALTHCHECK` -> `http://127.0.0.1:8000/metrics` | Gunicorn/Flask process is alive and answering HTTP requests | **Healthy (`200`)** |
| **Scrape Health** | Prometheus `up{job="demo-app"}` | Prometheus can reach `app:8000/metrics` | **`1` (UP)** |
| **Service Availability** | Synthetic probe `synthetic_url_up` -> `http://app:8000/health` | Application health endpoint reports ready to serve traffic | **`0` (HTTP 503)** |

**NOC / SRE Takeaway:** Never assume a firing `SyntheticURLDown` alert means the server or container crashed. Comparing `synthetic_url_up == 0` against `up{job="demo-app"} == 1` immediately tells an L1/L2 engineer that the process is running and reachable—narrowing triage to application logic, configuration flags, or downstream dependencies rather than blindly restarting containers.

## 3. Key PromQL Queries Explained

- `synthetic_url_up`: Instant gauge (`1` = healthy HTTP 200, `0` = probe failure). Used in `SyntheticURLDown` (`synthetic_url_up == 0` for `20s`).
- `synthetic_probe_duration_seconds`: Measures end-to-end synthetic probe latency from `synthetic` to `app`.
- `up{job="demo-app"}`: Built-in Prometheus scrape health metric (`1` = last scrape succeeded, `0` = scrape failed). Used in `DemoAppMetricsUnavailable`.
- `sum(demo_http_requests_total{status="503"})`: Total HTTP 503 responses counted by the Flask app since container start (absent until the first 503 occurs).

## 4. Alert Lifecycle (`Inactive -> Pending -> Firing -> Alertmanager -> Resolved`)

1. **Inactive:** `synthetic_url_up == 1`.
2. **Pending:** `synthetic_url_up == 0` is true, but the `for: 20s` persistence timer has not yet elapsed. Brief blips (e.g., our 7-second test outage) return to `inactive` without paging anyone.
3. **Firing:** Condition held true for 20+ seconds (`14:12:38.217Z` in `DEMO-001`). Prometheus forwards the alert to Alertmanager.
4. **Alertmanager (`group_wait: 5s`):** Groups related alerts and dispatches to the `local-only` receiver (`19:42:44+05:30` in `DEMO-001`).
5. **Resolved:** `/health` returns 200 -> `synthetic_url_up` returns to `1` -> Prometheus clears `SyntheticURLDown` (`inactive`) and notifies Alertmanager (`active_alerts=0`).

## 5. Docker Compose vs. Kubernetes (`kind`) vs. Velero

- **Docker Compose:** Best for local multi-service stacks on one host. Declaratively starts containers on one bridge network; does not automatically reschedule crashed containers across nodes or provide cluster-level Service discovery across machines.
- **Kubernetes (`kind`):** Schedules declarative `Pod` replicas via `Deployment` controllers, separates traffic routing (`readinessProbe` on `/health`) from process restarts (`livenessProbe` on `/metrics`), enforces Pod security contexts (`runAsNonRoot`, `readOnlyRootFilesystem`, `drop: ["ALL"]`), and self-heals deleted Pods automatically.
- **Velero + MinIO:** Backs up Kubernetes API objects (Namespaces, Deployments, Services, ConfigMaps) to S3-compatible object storage (`MinIO` locally) and restores them after namespace deletion—complementing GitOps/IaC for cluster recovery drills.

## 6. Common Troubleshooting Commands (Windows PowerShell)

```powershell
# Validate Compose syntax safely without printing .env secrets
docker compose config --quiet

# Check container health and port bindings
docker compose ps

# Inspect app and synthetic state-transition logs
docker compose logs --tail=50 app synthetic

# Verify Kubernetes context before any cluster command
kubectl config current-context
kubectl -n incident-lab get pods,svc
```
