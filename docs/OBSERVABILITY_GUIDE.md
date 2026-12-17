# Centralized Logging & Distributed Tracing Guide

## 1. Centralized Logging (Loki + Grafana Alloy)

- **Why Grafana Alloy instead of Promtail?** Promtail reached End of Life in March 2026. Grafana Alloy (`v1.23.0`) is Grafana's actively maintained collector.
- **Socketless collection:** Instead of mounting `/var/run/docker.sock` (which grants root-equivalent host Docker control), [advanced/app/app.py](../advanced/app/app.py) and [advanced/synthetic/probe.py](../advanced/synthetic/probe.py) write structured JSON logs to a shared `lab_logs` volume (`/var/log/lab/*.jsonl`, owned by UID `65534`), and Alloy (`user: "65534:65534"`) reads `/var/log/lab/*.jsonl` read-only.
- **Cardinality control:** Alloy promotes only `service` and `level` as Loki stream labels—`trace_id` and `request_id` stay inside the JSON body so Loki's index never explodes.
- **Note on Prometheus/Alertmanager Compose logs:** In our Compose test, `app` and `synthetic` streams appeared in Loki (`['cloud-incident-lab-advanced', 'synthetic-probe']`), while Prometheus/Alertmanager stdout logs remain accessible via `docker compose logs`.

### LogQL Examples (for NOC & SRE Triage)

```logql
# All logs for the advanced Flask app parsed as JSON
{job="cloud-incident-lab", service="cloud-incident-lab-advanced"} | json

# Error logs only
{job="cloud-incident-lab", level="ERROR"} | json

# Find every log line belonging to a specific failing request trace
{job="cloud-incident-lab"} | json | trace_id="0043f4b4dfc4d925a65aed053e797ab2"

# Error rate by service per minute
sum by (service) (rate({job="cloud-incident-lab", level="ERROR"}[1m]))
```

## 2. Distributed Tracing (OpenTelemetry -> Collector -> Tempo)

### Key Concepts
- **Trace:** End-to-end record of one request's journey (`trace_id`, 32 hex chars).
- **Span:** One timed unit of work (`span_id`, 16 hex chars), linked to its parent via `parentSpanId`.
- **Context propagation:** `FlaskInstrumentor` captures incoming headers/context and keeps the active span in thread-local context so child spans (`validate_request`, `inventory_lookup`, `downstream_dependency`) and JSON logs share the exact same `trace_id`.

### Observed Multi-Operation Error Trace (`GET /api/workflow?fail_dep=1`)

In our live verification ([advanced/evidence/01-logs-traces-sre.txt](../advanced/evidence/01-logs-traces-sre.txt)), one failed call (`HTTP 502`, `trace_id=0043f4b4dfc4d925a65aed053e797ab2`) produced 4 correlated spans in Tempo:
1. `GET /api/workflow` (root span, `STATUS_CODE_ERROR`)
2. `validate_request` (child span)
3. `inventory_lookup` (child span)
4. `downstream_dependency` (child span, `STATUS_CODE_ERROR`, `"downstream payment service returned HTTP 503"`)

Querying Loki with `trace_id="0043f4b4dfc4d925a65aed053e797ab2"` returned the exact 2 matching JSON log lines (`ERROR` exception log + `INFO` HTTP `502` completion log), proving **Metrics -> Traces -> Logs correlation** in Grafana (`derivedFields` on Loki + `tracesToLogsV2` on Tempo).
