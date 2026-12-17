"""Per-application SLI/SLO/Error Budget engine and measured MTTD/MTTR reporting."""

from __future__ import annotations

import http.client
import json
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def calculate_slo_metrics(availability_ratio: float | None, slo_target_percent: float = 99.0, window_days: int = 7) -> dict[str, Any]:
    """Calculate SLI, training SLO budget remaining, and current burn rate."""
    error_budget_fraction = max(1e-9, (100.0 - slo_target_percent) / 100.0)
    total_budget_minutes = round(window_days * 24 * 60 * error_budget_fraction, 2)

    if availability_ratio is None:
        return {
            "slo_target_percent": slo_target_percent,
            "window_days": window_days,
            "is_training_slo": True,
            "note": "Illustrative training SLO only; not a contractual SLA.",
            "sli_percent": None,
            "error_budget_total_minutes": total_budget_minutes,
            "error_budget_remaining_percent": None,
            "burn_rate": None,
        }

    clamped = max(0.0, min(1.0, float(availability_ratio)))
    error_ratio = 1.0 - clamped
    burn_rate = round(error_ratio / error_budget_fraction, 3)
    consumed_ratio = error_ratio / error_budget_fraction
    remaining_percent = round(max(0.0, (1.0 - consumed_ratio) * 100.0), 2)

    return {
        "slo_target_percent": slo_target_percent,
        "window_days": window_days,
        "is_training_slo": True,
        "note": "Illustrative training SLO only; not a contractual SLA.",
        "sli_percent": round(clamped * 100.0, 4),
        "error_budget_total_minutes": total_budget_minutes,
        "error_budget_remaining_percent": remaining_percent,
        "burn_rate": burn_rate,
    }


def _prom_query_scalar(prom_port: int, expr: str, timeout: float = 3.0) -> float | None:
    path = "/api/v1/query?" + urllib.parse.urlencode({"query": expr})
    conn = http.client.HTTPConnection("127.0.0.1", int(prom_port), timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        if resp.status >= 400:
            return None
        payload = json.loads(resp.read().decode("utf-8"))
        if payload.get("status") != "success":
            return None
        results = payload.get("data", {}).get("result", [])
        if not results:
            return None
        return float(results[0]["value"][1])
    except Exception:  # noqa: BLE001
        return None
    finally:
        conn.close()


def evaluate_app_sre(app: dict[str, Any], prom_port: int = 9090) -> dict[str, Any]:
    """Query Prometheus for an app's availability, p95 latency, error rate, and SLO budget."""
    name = app["name"]
    slo_cfg = app.get("slo", {}) or {}
    if "availability_target" in slo_cfg:
        target_pct = float(slo_cfg["availability_target"]) * 100.0
    else:
        target_pct = float(slo_cfg.get("availability_target_percent", 99.0))
    window_days = int(slo_cfg.get("window_days", 7))
    latency_target_ms = float(slo_cfg.get("latency_p95_ms", 500))

    avail_15m = _prom_query_scalar(prom_port, f'avg_over_time(probe_success{{app="{name}"}}[15m])')
    latest_up = _prom_query_scalar(prom_port, f'probe_success{{app="{name}"}}')
    avg_latency_s = _prom_query_scalar(prom_port, f'avg_over_time(probe_duration_seconds{{app="{name}"}}[15m])')
    http_5xx = _prom_query_scalar(
        prom_port,
        f'sum(rate(http_server_request_duration_seconds_count{{app="{name}",http_response_status_code=~"5.."}}[5m]))',
    )

    slo_summary = calculate_slo_metrics(avail_15m if avail_15m is not None else latest_up, target_pct, window_days)
    slo_summary.update(
        {
            "app": name,
            "latest_probe_up": latest_up,
            "avg_latency_ms_15m": round(avg_latency_s * 1000.0, 2) if avg_latency_s is not None else None,
            "latency_target_ms": latency_target_ms,
            "otel_5xx_rate_5m": round(http_5xx, 4) if http_5xx is not None else None,
        }
    )
    return slo_summary


def _parse_iso(ts: str) -> datetime:
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_incident_metrics(started_at: str, detected_at: str, resolved_at: str) -> dict[str, Any]:
    """Compute measured MTTD and MTTR in seconds from real incident timestamps."""
    t_start = _parse_iso(started_at)
    t_detect = _parse_iso(detected_at)
    t_resolve = _parse_iso(resolved_at)
    if t_detect < t_start:
        raise ValueError("detected_at cannot precede started_at")
    if t_resolve < t_detect:
        raise ValueError("resolved_at cannot precede detected_at")
    return {
        "started_at": started_at,
        "detected_at": detected_at,
        "resolved_at": resolved_at,
        "mttd_seconds": round((t_detect - t_start).total_seconds(), 2),
        "mttr_seconds": round((t_resolve - t_detect).total_seconds(), 2),
        "total_duration_seconds": round((t_resolve - t_start).total_seconds(), 2),
    }


def generate_reliability_report(
    config: dict[str, Any],
    root_dir: str | Path,
    *,
    incident_records: list[dict[str, Any]] | None = None,
) -> Path:
    """Create a Markdown reliability and SLO summary report inside .appops/reports/."""
    root = Path(root_dir).resolve()
    prom_port = int(config.get("ports", {}).get("prometheus", 9090))
    reports_dir = root / ".appops" / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out_path = reports_dir / f"sre-reliability-{stamp}.md"

    lines = [
        f"# AppOps Local — Reliability & SRE Report ({config.get('project', 'appops')})",
        "",
        f"- Generated: `{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}`",
        "- Note: Configured SLOs are illustrative training targets, not contractual SLAs.",
        "",
        "## Per-Application SLI / SLO Summary",
        "",
        "| Application | Scope | Mode | Latest Up | 15m SLI (%) | Training SLO (%) | Error Budget Rem (%) | Burn Rate | Avg Latency 15m (ms) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for app in config.get("applications", []):
        sre = evaluate_app_sre(app, prom_port=prom_port)
        lines.append(
            f"| `{app['name']}` | `{app['target_scope']}` | `{app['mode']}` | "
            f"`{sre['latest_probe_up']}` | `{sre['sli_percent']}` | `{sre['slo_target_percent']}` | "
            f"`{sre['error_budget_remaining_percent']}` | `{sre['burn_rate']}` | `{sre['avg_latency_ms_15m']}` |"
        )

    if incident_records:
        lines.extend(
            [
                "",
                "## Measured Incident Timelines",
                "",
                "| App | Started | Detected | Resolved | MTTD (s) | MTTR (s) | Summary |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for rec in incident_records:
            m = compute_incident_metrics(rec["started_at"], rec["detected_at"], rec["resolved_at"])
            lines.append(
                f"| `{rec.get('app', '')}` | `{m['started_at']}` | `{m['detected_at']}` | `{m['resolved_at']}` | "
                f"`{m['mttd_seconds']}` | `{m['mttr_seconds']}` | {rec.get('summary', '')} |"
            )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
