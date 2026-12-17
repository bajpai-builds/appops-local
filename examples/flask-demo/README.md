# Reference Integration: Python Flask Demo Application

The original project's Flask application in `app/` and OpenTelemetry-instrumented version in `advanced/app/` remain the primary reference integrations for AppOps Local.

Quick registration against a local instance on `http://127.0.0.1:8000`:

```powershell
.\appops.ps1 add --name flask-demo --type flask --mode local --scope local `
  --url http://127.0.0.1:8000 --health-path /health --metrics-path /metrics
```
