# Advanced SRE Platform Architecture

## 1. Overview & Modular Design

All advanced extensions live under `advanced/` (plus CI workflow in `.github/workflows/ci.yml` and documentation in `docs/`) so the core 5-container lab (`compose.yaml`, `app/`, `synthetic/`, `k8s/`) remains 100% backward-compatible and intact.

```text
  [ Host: 127.0.0.1 only ]
     |-- :8000  --> advanced-app (Flask, Gunicorn gthread, OTel SDK, JSON logs)
     |-- :9090  --> prometheus (SLI recording rules, burn-rate alerts, json logs)
     |-- :9093  --> alertmanager (local-only alerts)
     |-- :3000  --> grafana (Prometheus + Loki + Tempo correlated UI)
     |-- :3100  --> loki (centralized JSON logs)
     |-- :12345 --> alloy (log collector; replaces EOL Promtail)
     |-- :4318  --> otel-collector (OTLP receiver -> Tempo)
     '-- :3200  --> tempo (distributed trace backend)

  [ Separate Disposable Kind Clusters ]
     1. kind-incident-lab          (core K8s app + basic Velero/MinIO)
     2. kind-incident-lab-advanced (Calico v3.33.1 CNI + Helm + Kustomize
                                    + PVC Velero kopia DR + Flux v2.10.2 GitOps)
```

## 2. Verified Component & Licence Matrix (Free OSS Only)

| Component | Version | Licence | Role |
| :--- | :--- | :--- | :--- |
| **Flask / Gunicorn / prometheus-client** | `3.1.3` / `26.0.0` / `0.27.0` | BSD-3 / MIT / Apache-2.0 | Demo service & metrics exporter |
| **OpenTelemetry Python SDK & Flask** | `1.46.2` / `0.67b2` | Apache-2.0 | Request tracing & child spans |
| **OpenTelemetry Collector** | `0.167.0` | Apache-2.0 | OTLP trace receiver & batch processor |
| **Grafana Loki & Alloy** | `3.7.11` (`AGPL-3.0`) / `v1.23.0` (`Apache-2.0`) | AGPL-3.0 / Apache-2.0 | Centralized logging (replaces EOL Promtail) |
| **Grafana Tempo** | `3.1.2` | AGPL-3.0 | Distributed trace storage & query |
| **Grafana k6** | `2.4.0` | AGPL-3.0 | Bounded local load testing |
| **Calico CNI** | `v3.33.1` | Apache-2.0 | Enforces Kubernetes NetworkPolicy |
| **Helm & Flux** | `v4.3.3` / `v2.10.2` | Apache-2.0 | Packaging & GitOps reconciliation |
| **Velero & AWS Plugin** | `v1.18.5` / `v1.14.5` | Apache-2.0 | Backup/restore + Kopia PVC FS-backup |
| **Security Scanners** | Gitleaks `v8.30.1` (`MIT`), Bandit `1.9.4` (`Apache-2.0`), pip-audit `2.10.1` (`Apache-2.0`), Hadolint `v2.16.1` (`GPL-3.0`), Trivy `v0.77.0` (`Apache-2.0`), Syft `v1.58.0` (`Apache-2.0`), kube-linter `v0.8.3` (`Apache-2.0`) | OSS | Secret, SAST, CVE, Dockerfile, K8s & SBOM checks |

## 3. Resource Management via Compose Profiles

Because the host laptop has `15.68 GB` total RAM (`~7.59 GiB` Docker VM), [advanced/compose.yaml](../advanced/compose.yaml) separates services using Compose profiles (`core`, `logging`, `tracing`, `loadtest`). Observed memory across all 9 running observability containers (`core` + `logging` + `tracing`) was **~487 MiB total**. Core Compose and `kind-incident-lab-advanced` are run sequentially rather than simultaneously.
