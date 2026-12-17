# Demo Incident Report: DEMO-001

- **Incident ID:** DEMO-001
- **Environment:** Local Docker Compose lab (fictional local demonstration; no real users, employer infrastructure, or customer data affected)
- **Trigger time (local):** `2026-12-17T19:42:17+05:30` (`14:12:17Z`)
- **Synthetic probe detection time:** `2026-12-17T19:42:17.983+05:30` (`14:12:17.983Z`) — `UP -> DOWN (HTTP 503)`
- **Prometheus pending time:** `2026-12-17T19:42:31+05:30` (rule `SyntheticURLDown` observed `pending`; `startsAt` recorded as `14:12:38.217Z` / `19:42:38+05:30`)
- **Alertmanager notification received:** `2026-12-17T19:42:44+05:30`
- **Investigation & remediation start:** `2026-12-17T19:43:02+05:30`
- **Service restoration time (`/health` HTTP 200):** `2026-12-17T19:43:02+05:30` (`14:13:02.917Z` probe `DOWN -> UP`)
- **Alert resolution time (Prometheus `inactive` & Alertmanager `0` active alerts):** `2026-12-17T19:43:10+05:30`
- **Measured service outage duration:** **45 seconds** (`19:42:17+05:30` to `19:43:02+05:30`)
- **Measured end-to-end alerting lifecycle (trigger to alert cleared):** **53 seconds** (`19:42:17+05:30` to `19:43:10+05:30`)
- **Impact:** Fictional local demo `/health` endpoint returned HTTP `503` for 45 seconds. `/metrics` remained HTTP `200` (`up{job="demo-app"} = 1`), and no real users were affected.
- **Evidence:**
  - [evidence/01-baseline.txt](../evidence/01-baseline.txt)
  - [evidence/02-incident-and-recovery.txt](../evidence/02-incident-and-recovery.txt)
  - [evidence/03-drill-logs.txt](../evidence/03-drill-logs.txt)

## Timeline

| Local Time (`+05:30`) | UTC | Event |
| :--- | :--- | :--- |
| `19:42:15` | `14:12:15Z` | Baseline verified: `GET /health` HTTP `200`, `synthetic_url_up=1`, `up{job="demo-app"}=1`. |
| `19:42:17` | `14:12:17Z` | Triggered controlled failure via authenticated `POST /simulate/fail?enabled=1`. App logged `failure_enabled=True`. |
| `19:42:17.983` | `14:12:17.983Z` | Synthetic probe logged `Synthetic target state transition: UP -> DOWN (HTTP 503)`. |
| `19:42:21` | `14:12:21Z` | Direct verification confirmed `/health` returned HTTP `503` while `/metrics` continued returning HTTP `200`. |
| `19:42:31` | `14:12:31Z` | Prometheus recorded `synthetic_url_up=0`, `up_demo_app=1`, `503_total=3`, and `SyntheticURLDown` state=`pending`. |
| `19:42:38.217` | `14:12:38.217Z` | `SyntheticURLDown` met `for: 20s` threshold and transitioned to `firing`. |
| `19:42:44` | `14:12:44Z` | Alertmanager confirmed `SyntheticURLDown` active (`severity=critical`). |
| `19:42:56` | `14:12:56Z` | Prometheus rule poll confirmed `firing`, `503_total=8`, `up_demo_app=1`. |
| `19:43:00` | `14:13:00Z` | Grafana Prometheus datasource query returned `synthetic_url_up = 0`. |
| `19:43:02` | `14:13:02Z` | Remediated via authenticated `POST /simulate/fail?enabled=0`; probe logged `DOWN -> UP (HTTP 200)`. |
| `19:43:04` | `14:13:04Z` | Direct check confirmed `GET /health` HTTP `200`. |
| `19:43:10` | `14:13:10Z` | `synthetic_url_up=1`, Prometheus alert state=`inactive`, Alertmanager active alerts=`0`. |

## Investigation, Root Cause & Remediation

- **Investigation:** Followed [docs/RUNBOOK.md](RUNBOOK.md). Confirmed `/health` returned `503`, `up{job="demo-app"}` remained `1`, and `app` container healthcheck (`/metrics`) stayed `healthy`—proving the Gunicorn/Flask process was alive and the outage was isolated to `/health`. Inspected `docker compose logs app synthetic`, confirming `Demo failure state updated: failure_enabled=True`.
- **Root Cause:** Deliberate demo failure flag enabled via authenticated `POST /simulate/fail?enabled=1`.
- **Remediation:** Disabled demo failure flag via authenticated `POST /simulate/fail?enabled=0`.
- **Verification:** `/health` returned HTTP `200`, `synthetic_url_up` returned to `1`, `SyntheticURLDown` returned to `inactive`, and Alertmanager cleared to `0` active alerts.

## Corrective & Preventive Actions

- **Corrective:** Restored demo failure flag; verified all 5 containers healthy.
- **Preventive (already implemented):** Simulation endpoints require `X-Sim-Token` (`hmac.compare_digest`), invalid/weak tokens fail closed, Gunicorn uses `gthread` (`--threads 4`) so slow-endpoint tests do not starve `/health`, and Docker `HEALTHCHECK` tests `/metrics` rather than `/health`.
- **What went well:** Clear separation between process liveness (`/metrics`), scrape health (`up{job="demo-app"}`), and endpoint availability (`synthetic_url_up`) prevented misdiagnosing a `/health` 503 as a crashed container.
- **Trade-off / Improvement note:** Alert persistence `for: 20s` prevented transient sub-20s blips from paging, adding ~21–27 seconds between outage start and Alertmanager receipt. In real operations, shorter `for:` windows reduce TTD at the cost of higher false-positive page noise.
