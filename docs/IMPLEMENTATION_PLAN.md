# Implementation plan and learning outcomes

## Week 1: Baseline (2–3 hours)
- Install Docker Compose on personal machine.
- Run the stack, explore health endpoint and `/metrics`.
- Confirm Grafana datasource and dashboard panels.
- Deliverable: baseline screenshot, architecture summary.

## Week 2: Incident drill (2–3 hours)
- Trigger controlled outage; observe `SyntheticURLDown` and Alertmanager.
- Follow runbook and restore the service; write a report with real timestamps from your local experiment.
- Deliverable: incident timeline and before/after metrics.

## Week 3: Reliability hardening (3–5 hours)
- Add tests, alert thresholds, and CI checks.
- Optional: deploy same app to kind and add readiness/liveness probes.
- Deliverable: tested repository and reproducible instructions.

## Week 4: Portfolio packaging (1–2 hours)
- Remove secrets and personal data; upload code and screenshots to GitHub.
- Add a short write-up explaining alert latency, false positives, and escalation boundaries.
- Deliverable: shareable repository and LinkedIn project summary.

## Suggested LinkedIn project entry (after you complete the work)
**Cloud Incident Response & Observability Lab** — Built a local Docker-based demo service with synthetic availability checks, Prometheus alerting, Grafana dashboards, and a documented outage runbook. Simulated and investigated a controlled service failure, validated alerting and recovery, and produced an incident timeline. (Only claim steps you actually complete.)
