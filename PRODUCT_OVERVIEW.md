# Product Overview — AppOps Local

**AppOps Local — Monitor. Test. Understand. Improve.**

AppOps Local is a free, local-first, open-source developer platform built on top of our hardened Cloud Incident Response & SRE Lab. It lets any developer connect a website, local application, Docker Compose stack, or OpenTelemetry service and immediately gain synthetic availability checks, Prometheus metrics, centralized Loki logs, Tempo distributed tracing, bounded k6 load testing, directory-scoped security scanning, and SRE reliability reports — without paying for cloud monitoring or exposing services to the internet.

## Key Capabilities

1. **Three Connection Modes**
   - **Mode 1 — URL-Only Monitoring:** Register any HTTP/HTTPS URL with zero source code modifications using Prometheus Blackbox Exporter.
   - **Mode 2 — Local / Docker Integration:** Connect localhost apps, Docker Compose projects via a non-invasive override (`appops-local_appops-net`), or local `kind` Kubernetes services without mounting `/var/run/docker.sock`.
   - **Mode 3 — Deep Telemetry (OpenTelemetry):** Copyable zero-code and SDK guides/examples for Python, Node.js, Java, and `.NET` (plus extensible adapters for Go and PHP).

2. **Developer CLI (`appops`) & Local Control UI**
   - 16 subcommands: `doctor`, `init`, `add`, `list`, `status`, `up`, `down`, `test`, `load-test`, `logs`, `dashboard`, `report`, `remove`, `ui`, `security-scan`, `integrate`.
   - Local Flask Control UI bound strictly to `127.0.0.1:8085` showing connected apps, live probe states, training SLO error budgets, active alerts, and Grafana deep links.

3. **Security & Isolation First**
   - SSRF protection validating schemes, DNS resolution, cloud metadata blocking (`169.254.169.254`), `local` vs `public` target scoping, redirect revalidation, and secret header stripping.
   - All published ports bound strictly to `127.0.0.1`.
   - Explicit `--acknowledge-authorization` gate required for public targets or `stress` k6 load tests.
   - Directory-scoped local OSS security tools (Gitleaks, Bandit, pip-audit, Hadolint, Trivy, Syft, kube-linter) with honest coverage statements.
