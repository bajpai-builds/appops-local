# Advanced SRE Learning Path, Exercises & Interview Prep

## 1. Practical Hands-On Exercises

1. **LogQL + Tempo Correlation Drill:**
   - Start the observability stack: `docker compose -f advanced\compose.yaml --env-file .env --profile core --profile logging --profile tracing up -d`
   - Call `curl.exe -s http://127.0.0.1:8000/api/workflow?fail_dep=1` and copy the returned `trace_id`.
   - In Grafana (`http://127.0.0.1:3000`) -> Explore -> Loki, run `{job="cloud-incident-lab"} | json | trace_id="<trace_id>"` and click the **TraceID** derived link to jump straight into Tempo's 4-span trace.
2. **Error Budget Math Exercise:**
   - Using a `99.0%` rolling 7-day training SLO (`1%` error budget), if your service serves `100,000` requests over 7 days, how many failed 5xx requests exhaust 100% of the budget? *(Answer: `1,000` failed requests.)*
3. **NetworkPolicy Troubleshooting Exercise:**
   - In `kind-incident-lab-advanced`, inspect `kubectl -n incident-lab-helm describe networkpolicy adv-app-netpol` and explain why a Pod without `access=allowed-client` times out while kubelet readiness probes still succeed.
4. **Velero PVC DR Exercise:**
   - Explain why `rancher.io/local-path` (`hostPath`) PVs were skipped by Velero `PodVolumeBackup` in `kind` while `local` PVs (`spec.local.path`) succeeded with `kopia`.

## 2. Advanced SRE Interview Questions & Answers (Based on Your Implemented Lab)

1. **Q: Why did you replace Promtail with Grafana Alloy?**
   A: Promtail reached End of Life in March 2026; Grafana Alloy (`v1.23.0`) is the supported collector for Loki logs and telemetry pipelines.
2. **Q: How did Alloy collect JSON logs without mounting `/var/run/docker.sock`?**
   A: `advanced/app` and `advanced/synthetic` write JSON logs to a shared `lab_logs` volume (`/var/log/lab/*.jsonl`, owned by `65534:65534`), which Alloy (`user: "65534:65534"`) tails read-only.
3. **Q: Why keep `trace_id` and `request_id` out of Loki stream labels and Prometheus metric labels?**
   A: Unique IDs create unbounded label cardinality, causing Prometheus TSDB memory exhaustion and Loki index bloat. Keep bounded labels (`service`, `level`, `route`, `status`) and query `trace_id` via LogQL `| json`.
4. **Q: Why did `1 - (sum(rate(http_requests_total{status=~"5.."}[5m])) / ...)` return empty before the first 5xx error?**
   A: In PromQL, an unobserved metric returns an empty vector, and `empty / scalar = empty`. Wrapping the numerator in `(... or vector(0))` guarantees `1.0` when 5xx errors are `0`.
5. **Q: Why did 80 injected 5xx errors exhaust our 7-day error budget (`-0.1839`) without firing `HighErrorBudgetBurnFast`?**
   A: After ~6,748 successful `k6` requests in the 5-minute window, 80 failures equaled a `1.18%` error rate—crossing the `1%` 7d budget while staying below the `14.4%` (`14.4x`) fast-page threshold.
6. **Q: How did `k6` load testing expose application saturation?**
   A: Throughput rose from `143.52 req/s` (`10` VUs, `p95=36.89ms`) to `205.48 req/s` (`25` VUs, `p95=119.15ms`), then flattened at `201.92 req/s` (`50` VUs, `p95=292.48ms`) due to 4 Gunicorn `gthread` threads on `0.50` CPU.
7. **Q: Why wasn't default `kindnet` sufficient for Kubernetes `NetworkPolicy` testing?**
   A: `kindnet` ignores `NetworkPolicy` enforcement. Creating `kind-incident-lab-advanced` with `disableDefaultCNI: true` and Calico `v3.33.1` enforced real packet drops (`200` allowed vs `TimeoutError` denied).
8. **Q: What did `Velero` + `kopia` prove in your PVC disaster-recovery test?**
   A: Backing up a `local` PV to MinIO (`5.59s`), deleting namespace + PV + wiping `/var/local-dr-pv-src`, and restoring onto an empty `/var/local-dr-pv-dst` (`6.26s` restore, `54.34s` RTO) preserved the exact SHA-256 hash (`95d83056...`).
9. **Q: What did Trivy show when scanning `advanced-app:latest`?**
   A: `0` HIGH/CRITICAL CVEs in Python packages (`python-pkg`), while `debian 13.8` OS base packages accounted for all `60` HIGH findings (`0` CRITICAL)—highlighting why base-image patching matters.
10. **Q: How did Flux GitOps (`v2.10.2`) prove declarative reconciliation locally?**
    A: Serving a local bare Git repository over Smart HTTP (`git-http-backend`), Flux reconciled Commit 1 (`6b903c2`, `replicas=1`) and then Commit 2 (`81fe4eb`, `replicas=2`), scaling `gitops-demo-app` automatically with zero external remotes.
