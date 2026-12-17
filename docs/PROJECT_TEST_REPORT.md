# Project Test Report

All results below reflect actual commands executed on Windows 11 (`py -3.12` CPython 3.12.10, Docker Desktop `28.5.1`, Docker Compose `v2.40.3-desktop.1`) inside `<REPO_ROOT>`.

---

## 1. Phase 2 — Static, Syntax, Unit & Official Config Validation

| Check | Scope / Target | Result | Evidence / Notes |
| :--- | :--- | :--- | :--- |
| Python bytecode compile (`py_compile`) | `app/app.py`, `synthetic/probe.py`, `tests/*.py` | **PASS** | Exit code `0` after final Python edit |
| Unit & security test suite (`unittest`) | `tests/test_app.py` (9 tests), `tests/test_probe.py` (6 tests) | **PASS** (`15/15`) | `Ran 15 tests in 0.674s - OK` |
| Static YAML/JSON & security check | `tests/validate_configs.py` (`yaml.safe_load`, `json.load`) | **PASS** | 6 YAML + 1 JSON validated; Compose rules `PASS`; `.gitignore` & `.env.example` `PASS`; 25 files scanned, 0 leaks |
| Docker Compose validation | `docker compose config --quiet` | **PASS** | Exit code `0`, zero secrets printed |
| Prometheus official validator | `promtool check config` & `promtool check rules` | **PASS** | `SUCCESS: /etc/prometheus/prometheus.yml` (1 rule file, 2 rules) |
| Alertmanager official validator | `amtool check-config /etc/alertmanager/alertmanager.yml` | **PASS** | `SUCCESS` (1 receiver, 0 errors) |

---

## 2. Phase 3 & Phase 4 — Core Stack Baseline & Observability

| Check | Expected | Actual | Pass/Fail | Evidence |
| :--- | :--- | :--- | :--- | :--- |
| 5 Compose services running & healthy | `app`, `synthetic`, `prometheus`, `alertmanager`, `grafana` healthy | All 5 `Up (healthy)` | **PASS** | `docker compose ps` |
| App `/health` baseline | HTTP 200 `{"status": "ok"}` | HTTP 200 `{"status": "ok"}` | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| App `/metrics` endpoint | HTTP 200 Prometheus text | HTTP 200 (`20` `demo_http_*` lines) | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| Prometheus scrape targets | `demo-app` and `synthetic-probe` UP | Both `health=up` | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| PromQL baseline queries | `synthetic_url_up=1`, `up=1`, nonzero duration, no 503s | `synthetic_url_up=1`, `duration=0.00186s`, `up=1`, `503=[]` | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| Alertmanager baseline | 0 active alerts | `active_alerts=0` | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| Grafana datasource & dashboard | Datasource OK; dashboard provisioned | `status="OK"`; `cloud-incident-lab` found | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |
| Host port bindings | `127.0.0.1` on `8000,3000,9090,9093`; `9101` unexposed | Confirmed via `netstat -ano` & `docker inspect` | **PASS** | [evidence/01-baseline.txt](../evidence/01-baseline.txt) |

---

## 3. Phase 5 & Phase 6 — Controlled Incident Drill & Recovery (`DEMO-001`)

| Check | Actual Observed Result | Pass/Fail | Evidence |
| :--- | :--- | :--- | :--- |
| Trigger outage (`POST /simulate/fail?enabled=1` with `X-Sim-Token`) | HTTP 200 `{'failure_enabled': True}` at `19:42:17+05:30` | **PASS** | [evidence/02-incident-and-recovery.txt](../evidence/02-incident-and-recovery.txt) |
| `/health` vs `/metrics` during outage | `/health` -> HTTP 503; `/metrics` -> HTTP 200; `app` container stayed `(healthy)` | **PASS** | [evidence/02-incident-and-recovery.txt](../evidence/02-incident-and-recovery.txt) |
| Synthetic probe detection | Logged `UP -> DOWN (HTTP 503)` at `14:12:17.983Z`; `synthetic_url_up=0` | **PASS** | [evidence/03-drill-logs.txt](../evidence/03-drill-logs.txt) |
| Alert firing & Alertmanager | `SyntheticURLDown` firing (`startsAt=14:12:38.217Z`); Alertmanager active (`19:42:44+05:30`) | **PASS** | [evidence/02-incident-and-recovery.txt](../evidence/02-incident-and-recovery.txt) |
| Grafana live query during outage | Datasource query returned `0` for `synthetic_url_up` | **PASS** | [evidence/02-incident-and-recovery.txt](../evidence/02-incident-and-recovery.txt) |
| Recovery (`enabled=0`) | `/health` -> HTTP 200 (`19:43:02`), `synthetic_url_up=1`, Alertmanager cleared (`19:43:10`) | **PASS** | [docs/INCIDENT_REPORT_DEMO-001.md](INCIDENT_REPORT_DEMO-001.md) |

---

## 4. Phase 7 — Reliability, Concurrency & Security Suite

| Scenario / Test | Observed Result | Pass/Fail | Evidence |
| :--- | :--- | :--- | :--- |
| Unauthenticated `/simulate/fail` & `/simulate/slow` | HTTP `401 {"error": "unauthorized"}` | **PASS** | [evidence/04-reliability-security-tests.txt](../evidence/04-reliability-security-tests.txt) |
| Invalid `X-Sim-Token` | HTTP `401 {"error": "unauthorized"}` | **PASS** | [evidence/04-reliability-security-tests.txt](../evidence/04-reliability-security-tests.txt) |
| Missing/short/weak server `SIMULATE_TOKEN` (unit test) | HTTP `503` fail closed | **PASS** | `tests/test_app.py` |
| Invalid inputs (`enabled=invalid`, `seconds=abc/99/-1/nan`) | HTTP `400` validation error | **PASS** | [evidence/04-reliability-security-tests.txt](../evidence/04-reliability-security-tests.txt) |
| Concurrent `/simulate/slow?seconds=4` vs `/health` | Slow endpoint took `4.0s`; 3 concurrent `/health` calls returned HTTP 200 in `0.0s, 0.016s, 0.0s` | **PASS** | [evidence/04-reliability-security-tests.txt](../evidence/04-reliability-security-tests.txt) |
| Brief 7s outage (`<20s` threshold) | Reached `pending` only; did not fire `SyntheticURLDown` | **PASS** | [evidence/04-reliability-security-tests.txt](../evidence/04-reliability-security-tests.txt) |
| Probe timeout & unexpected exception survival (unit test) | `synthetic_url_up=0`, counter incremented, probe loop survived | **PASS** | `tests/test_probe.py` |
| Container security (`docker inspect`) | Non-root users, `Privileged=false`, `CapDrop=["ALL"]`, `no-new-privileges:true`, no `docker.sock` mount | **PASS** | [evidence/05-container-security-inspect.txt](../evidence/05-container-security-inspect.txt) |
| Container restart (`docker compose restart app`) | Restarted cleanly to `Up 12 seconds (healthy)` with `--no-control-socket` | **PASS** | Phase 7 run output |

*Note on Windows `localhost` finding:* On Windows 11, calling `http://localhost:8000` from Python `urllib` incurs a ~2.0s IPv6 (`::1`) fallback delay before connecting to IPv4 `127.0.0.1:8000`. Using `http://127.0.0.1:8000` directly removes that Windows loopback IPv6 fallback delay.

---

## 5. Optional Extension Results — Phase 9 (`kind`) & Phase 10 (`Velero + MinIO`)

| Extension Test | Observed Result | Pass/Fail | Evidence |
| :--- | :--- | :--- | :--- |
| `kind` cluster `incident-lab` (`kindest/node:v1.37.0`) | Created; `kubectl config current-context` = `kind-incident-lab` | **PASS** | [evidence/06-kubernetes-kind.txt](../evidence/06-kubernetes-kind.txt) |
| Hardened `incident-lab-app` Deployment & Service | `1/1 Running`, `RESTARTS 0`, non-root `65534`, `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `drop: ALL` | **PASS** | [evidence/06-kubernetes-kind.txt](../evidence/06-kubernetes-kind.txt) |
| Kubernetes `port-forward` `/health` & `/metrics` | HTTP `200` `{"status":"ok"}` and Prometheus metrics text | **PASS** | [evidence/06-kubernetes-kind.txt](../evidence/06-kubernetes-kind.txt) |
| Pod self-healing (`kubectl delete pod`) | Replacement pod rolled out `1/1 Running` in ~7s | **PASS** | Phase 10 pre-check |
| MinIO + Velero `v1.18.5` (`velero-plugin-for-aws:v1.14.5`) | Both pods `1/1 Running`; `BackupStorageLocation/default` `Available` | **PASS** | [evidence/07-velero-backup-restore.txt](../evidence/07-velero-backup-restore.txt) |
| Velero backup (`velero-demo-backup-01`) | `Completed`, `0` errors, `0` warnings | **PASS** | [evidence/07-velero-backup-restore.txt](../evidence/07-velero-backup-restore.txt) |
| Simulated disaster + restore (`velero-demo-restore-01`) | Deleted `velero-demo-ns` (`NotFound`), restored `Completed` (`0` errors); `demo-web` `1/1 Running` and `demo-config` data verified intact | **PASS** | [evidence/07-velero-backup-restore.txt](../evidence/07-velero-backup-restore.txt) |

---

## 6. Evidence & Test Gaps Noted Honestly

- Interactive browser PNG screenshots of the Grafana dashboard were **not** generated automatically (all Grafana datasource/dashboard checks, PromQL values, and outage curves were verified via Grafana's authenticated HTTP API and captured as sanitized text/JSON evidence).
- `app/requirements.txt` pins direct and transitive packages (`==`) rather than `--require-hashes` across Windows (`win_amd64`) and Linux (`manylinux`) wheel platforms.
