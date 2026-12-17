# Changelog

All notable changes to **AppOps Local** will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-17

Initial public MVP release (`v0.1.0`).

### Added
- **AppOps CLI (`appops`) & Launchers (`appops.ps1`, `appops.sh`):** 16 commands (`doctor`, `init`, `add`, `list`, `status`, `up`, `down`, `test`, `load-test`, `logs`, `dashboard`, `report`, `remove`, `ui`, `security-scan`, `integrate`).
- **Declarative Schema & Dynamic Stack Generator:** `appops.yaml` validation, secret-key rejection, isolated `appops-local` Docker Compose generation with `basic` (Blackbox Exporter `v0.30.0`, Prometheus `v2.54.1`, Alertmanager `v0.27.0`, Grafana `11.2.0`), `metrics`, `logs` (Loki `3.7.11` + Alloy `v1.23.0`), `tracing` (Tempo `3.1.2` + OTel Collector `0.167.0`), and `testing` (`grafana/k6:2.4.0`) profiles, plus `$app`-templated Grafana dashboards.
- **SSRF & Secret Protection:** Scheme validation, pre-connect DNS/IP validation, cloud metadata blocking, `local` vs `public` scoping, per-hop redirect validation, cross-host credential stripping, and secret redaction in reports and Control UI.
- **Testing & SRE Engines:** Smoke checks, functional HTTP tests with `${ENV_VAR}` expansion & redaction, honest browser runtime detection, bounded k6 load profiles with authorization gates, training SLO error-budget metrics, and MTTD/MTTR reporting.
- **Local Control UI:** Read-only overview dashboard bound to `127.0.0.1:8085`.
- **Integrations, Examples & Docs:** Guides for Docker Compose overrides, Python, Node.js, Java, `.NET`, Go, Kubernetes (`kind`/Helm/Kustomize/Calico/Velero), sample apps (`examples/static-website`, `examples/node-demo`, `app/`), full product docs, `LICENSE`, `SECURITY.md`, and `THIRD_PARTY_NOTICES.md`.

### Preserved Foundations
- Preserved original hardened Cloud Incident Response Lab (`app/`, `synthetic/`, `compose.yaml`, `monitoring/`, `k8s/`) and `advanced/` SRE/Kubernetes/Velero/Flux modules as integrated reference labs.
