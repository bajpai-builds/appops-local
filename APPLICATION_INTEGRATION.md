# Application Integration Guide

AppOps Local supports connecting any application incrementally across three modes.

## Mode 1 — URL-Only Monitoring (Zero Code Changes)

Best for static websites, external domains you own, or quick black-box uptime checks.

```powershell
.\appops.ps1 add --name my-site --type website --mode url --scope public `
  --url https://example-owned-domain.com --health-path / --keyword Welcome
```

What you get: HTTP status, latency, DNS resolution timing, TLS certificate expiry monitoring, redirect behavior, alerts, and smoke checks.
Limitation: Cannot inspect internal container logs, SQL queries, or distributed trace spans.

## Mode 2 — Local / Docker Compose / Kubernetes Integration

Best for local development or Dockerized apps exposing `/health` and `/metrics`:

```powershell
.\appops.ps1 add --name flask-demo --type flask --mode docker --scope local `
  --url http://127.0.0.1:8000 --health-path /health --metrics-path /metrics
```

## Mode 3 — Deep OpenTelemetry Instrumentation

Best for correlating request latency, error logs, and distributed traces across services. Run:

```powershell
.\appops.ps1 integrate --target python --app my-api
```

Supported targets: `docker-compose`, `python`, `nodejs`, `java`, `dotnet`, `go`, `php`.
