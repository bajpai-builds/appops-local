# Reliability, Load & Controlled Failure Testing

All tests targeted only local fictional endpoints (`http://app:8000` inside Compose or `kind-incident-lab-advanced` Pods). No external or production systems were touched.

## 1. Bounded k6 Load Tests (`grafana/k6:2.4.0`, AGPL-3.0)

Test script: [k6_load.js](../advanced/loadtest/k6_load.js) calling `GET /health` and `GET /api/workflow` (`12s` per tier, `0.1s` think time).

| Concurrent VUs | Total Requests | Throughput (req/s) | Error % | p95 Latency | p99 Latency | Observation |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **10 VUs** | `1736` | `143.52 /s` | `0.00%` | `36.89 ms` | `52.56 ms` | Comfortably under thresholds |
| **25 VUs** | `2514` | `205.48 /s` | `0.00%` | `119.15 ms` | `160.96 ms` | Peak throughput reached |
| **50 VUs** | `2498` | `201.92 /s` | `0.00%` | `292.48 ms` | `405.40 ms` | **Saturation point:** 4 Gunicorn threads on `0.50` CPU hit queue contention (throughput flattened ~202 req/s while p95 more than doubled) |

Measured memory across all 9 running observability containers (`core` + `logging` + `tracing`): **~487 MiB total** (`tempo` `138.8MiB`, `loki` `67.7MiB`, `grafana` `66.2MiB`, `alloy` `57.2MiB`, `app` `53.7MiB`, `otel-collector` `36.3MiB`, `prometheus` `31.9MiB`, `synthetic` `19.9MiB`, `alertmanager` `15.6MiB`).

## 2. Controlled Failure Experiments (Expected vs. Actual)

| Experiment | Expected Behavior | Actual Verified Result |
| :--- | :--- | :--- |
| **App container restart** | Restarts cleanly to `healthy` | `docker compose restart app` recovered to `Up 12s (healthy)` |
| **Kubernetes Pod deletion** | Deployment recreates Pod automatically | Deleted Pod -> replacement Pod `1/1 Running` in ~7s |
| **Failed readiness probe** | Pod drops to `0/1 Ready`, `0` restarts | `/tmp/demo-fail` caused `0/1 Running (Restarts 0)`, then recovered to `1/1` |
| **Slow response (`/simulate/slow?seconds=4`)** | Slow endpoint delays `4s` without starving `/health` | `/simulate/slow` took `4.0s`; 3 concurrent `/health` calls returned in `0.0s–0.016s` |
| **HTTP 500 (`/simulate/error500`)** | Safe JSON `500`, OTel error span, redacted log | HTTP `500` with `trace_id` & `request_id`, no stack trace leaked |
| **HTTP 503 (`/simulate/fail?enabled=1`)** | `SyntheticURLDown` fires, `/metrics` stays `200` | Fired at `21s`, Alertmanager active, restored to `200` in `45s` (`DEMO-001`) |
| **Dependency outage (`/api/workflow?fail_dep=1`)** | HTTP `502`, child span `ERROR`, correlated Loki log | Tempo showed `downstream_dependency` error; Loki matched `trace_id` |
