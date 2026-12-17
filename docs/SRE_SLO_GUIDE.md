# SRE Engineering Guide: SLIs, SLOs & Error Budgets

## 1. Core Definitions

- **SLI (Service Level Indicator):** A quantitative ratio measuring user-facing behavior (`good_events / total_events`).
- **SLO (Service Level Objective):** A target threshold for an SLI over a rolling window. Here we use a **clearly labelled illustrative training SLO: `99.0%` over a rolling 7-day window** (not a real production SLA).
- **Error Budget:** `1 - SLO = 1% (0.01)` allowable unreliability over 7 days. Once consumed, reliability work takes priority over risky releases.
- **Burn Rate:** How fast the error budget is being consumed relative to the window (`1x` consumes 100% of the budget in 7 days; `14.4x` consumes 2% of a 30-day budget in 1h—here used as our fast-page illustrative threshold `14.4 * 0.01 = 14.4%` error rate).

## 2. Implemented SLIs & PromQL Rules ([sre_rules.yml](../advanced/monitoring/prometheus/sre_rules.yml))

| Rule | Meaning |
| :--- | :--- |
| `sli:availability:ratio_rate5m` | Synthetic availability `avg_over_time(synthetic_url_up[5m])` |
| `sli:request_success:ratio_rate5m` | Non-5xx HTTP request ratio (uses `or vector(0)` on 5xx numerator so 0 errors = `1.0`) |
| `sli:latency:p50_5m` / `p95_5m` / `p99_5m` | Latency quantiles via `histogram_quantile(...)` over bounded `route` labels |
| `slo:error_budget_remaining:7d` | `1 - ((1 - sli:request_success:ratio_rate7d) / 0.01)` |
| `HighErrorBudgetBurnFast` | Fires when **both** `5m` and `1h` error rates exceed `14.4%` (`for: 30s`) |
| `HighErrorBudgetBurnSlow` | Fires when **both** `30m` and `6h` error rates exceed `6%` (`for: 2m`) |

## 3. Observed Experiment Results

- During our `k6` load tests: `sli:request_success:ratio_rate5m = 1.0`, `slo:error_budget_remaining:7d = 1.0`, `p50 = 6.69ms`, `p95 = 47.81ms`, `p99 = 49.84ms`.
- During our 80-request 5xx fault burst ([advanced/evidence/02-load-and-burnrate.txt](../advanced/evidence/02-load-and-burnrate.txt)): `sli:request_success:ratio_rate5m` dropped to `0.98816` (`98.82%`), driving `slo:error_budget_remaining:7d` to `-0.1839` (`-18.4%` budget remaining), while `HighErrorBudgetBurnFast` stayed `inactive` because the 5m error rate (`1.18%`) was below the `14.4%` fast-burn trigger—demonstrating why multi-window thresholds prevent noisy paging on small error bursts.

## 4. Practical PromQL Exercises

1. Compute 5-minute error percentage: `(1 - sli:request_success:ratio_rate5m) * 100`
2. Find the slowest route by p95: `topk(3, histogram_quantile(0.95, sum by (route, le) (rate(http_request_duration_seconds_bucket[5m]))))`
3. Check why unbounded labels (`request_id`, `user_id`) must never be added to `http_requests_total`: every unique value creates a permanent time series in Prometheus TSDB, causing OOM crashes.
