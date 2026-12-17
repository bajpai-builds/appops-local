# Testing Guide — Smoke, Functional, Browser & Performance Testing

AppOps Local treats testing as a first-class workflow (`appops/testing/runner.py`):

1. **Smoke Tests (`appops test --type smoke`)**
   - Uses `safe_http_request` (SSRF-checked, redirect-revalidated, bounded 512 KB read).
   - Validates HTTP status codes and optional response keyword match.

2. **Functional / API Tests (`appops test --type functional`)**
   - Executes declarative cases under `applications[].tests` in `appops.yaml` with `${ENV_VAR}` header expansion and automatic redaction in JSON/HTML reports.

3. **Browser Testing (`appops test --type browser`)**
   - Evaluates whether Playwright/Chromium is locally available. If absent (noting `grafana/k6:2.4.0` has no bundled Chromium), reports `SKIP` honestly instead of faking browser coverage.

4. **Bounded Load Testing (`appops load-test`)**
   - Uses `grafana/k6:2.4.0` inside an isolated `--cap-drop=ALL --memory=256m` container:
     - `baseline`: 2 VUs, 10s
     - `small`: 5 VUs, 15s
     - `moderate`: 15 VUs, 15s
     - `stress`: 30 VUs, 15s (requires `--acknowledge-authorization`)
   - Public targets block load tests completely unless `--acknowledge-authorization` is explicitly passed.

5. **Reports (`.appops/reports/`)**
   - Every run writes escaped HTML and structured JSON reports with pass/fail counts, latency, and remediation notes.
