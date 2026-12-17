"""AppOps Local Control UI bound strictly to 127.0.0.1."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template_string

from appops.config.schema import load_and_validate_config
from appops.core.runtime import get_status
from appops.security.ssrf import redact_url
from appops.sre.engine import evaluate_app_sre

_INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AppOps Local — Control UI</title>
  <meta http-equiv="refresh" content="15">
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; margin: 2rem; background: #0f172a; color: #e2e8f0; }
    header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; padding-bottom: 1rem; }
    h1 { margin: 0; color: #38bdf8; font-size: 1.5rem; }
    .sub { color: #94a3b8; font-size: 0.9rem; }
    .links a { color: #38bdf8; margin-left: 1rem; text-decoration: none; font-weight: 600; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin: 1.25rem 0; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 1rem; }
    .card .label { color: #94a3b8; font-size: 0.8rem; text-transform: uppercase; }
    .card .value { font-size: 1.4rem; font-weight: 700; margin-top: 0.25rem; }
    table { width: 100%; border-collapse: collapse; margin: 1rem 0 2rem; background: #1e293b; border-radius: 8px; overflow: hidden; }
    th, td { padding: 0.75rem; border-bottom: 1px solid #334155; text-align: left; font-size: 0.9rem; }
    th { background: #0b1220; color: #94a3b8; }
    .up { color: #4ade80; font-weight: 700; }
    .down { color: #f87171; font-weight: 700; }
    .unknown { color: #fbbf24; font-weight: 700; }
    code { background: #0b1220; padding: 0.15rem 0.35rem; border-radius: 4px; color: #cbd5e1; }
  </style>
</head>
<body>
  <header>
    <div>
      <h1>AppOps Local — Monitor. Test. Understand. Improve.</h1>
      <div class="sub">Project: <code>{{ overview.project }}</code> | Bound strictly to <code>127.0.0.1</code></div>
    </div>
    <div class="links">
      <a href="http://127.0.0.1:{{ overview.ports.grafana }}/d/appops-overview" target="_blank" rel="noreferrer">Grafana Overview</a>
      <a href="http://127.0.0.1:{{ overview.ports.prometheus }}/targets" target="_blank" rel="noreferrer">Prometheus Targets</a>
      <a href="http://127.0.0.1:{{ overview.ports.alertmanager }}/" target="_blank" rel="noreferrer">Alertmanager</a>
      <a href="/api/overview">JSON API</a>
    </div>
  </header>

  <div class="grid">
    <div class="card"><div class="label">Connected Apps</div><div class="value">{{ overview.apps|length }}</div></div>
    <div class="card"><div class="label">Containers Tracked</div><div class="value">{{ overview.containers|length }}</div></div>
    <div class="card"><div class="label">Active Alerts</div><div class="value">{{ overview.active_alerts|length }}</div></div>
    <div class="card"><div class="label">Saved Test Reports</div><div class="value">{{ overview.reports|length }}</div></div>
  </div>

  <h2>Connected Applications</h2>
  <table>
    <thead>
      <tr>
        <th>Name</th><th>Type / Mode</th><th>Target</th><th>Health</th><th>Latency (15m)</th><th>15m SLI</th><th>Training SLO Rem.</th><th>Grafana</th>
      </tr>
    </thead>
    <tbody>
      {% for app in overview.apps %}
      <tr>
        <td><strong>{{ app.name }}</strong></td>
        <td><code>{{ app.type }}</code> / <code>{{ app.connection_mode }}</code></td>
        <td><code>{{ app.redacted_url }}</code></td>
        <td>
          {% if app.probe_up is sameas true %}<span class="up">UP</span>
          {% elif app.probe_up is sameas false %}<span class="down">DOWN</span>
          {% else %}<span class="unknown">UNKNOWN</span>{% endif %}
        </td>
        <td>{{ app.avg_latency_ms_15m if app.avg_latency_ms_15m is not none else "-" }} ms</td>
        <td>{{ app.sli_percent if app.sli_percent is not none else "-" }}%</td>
        <td>{{ app.error_budget_remaining_percent if app.error_budget_remaining_percent is not none else "-" }}%</td>
        <td><a style="color:#38bdf8" href="{{ app.grafana_url }}" target="_blank" rel="noreferrer">Dashboard</a></td>
      </tr>
      {% else %}
      <tr><td colspan="8">No applications registered yet. Run <code>appops add</code>.</td></tr>
      {% endfor %}
    </tbody>
  </table>

  <h2>Active Alerts</h2>
  <table>
    <thead><tr><th>Alert</th><th>Severity</th><th>App</th><th>State / Started</th></tr></thead>
    <tbody>
      {% for al in overview.active_alerts %}
      <tr>
        <td><strong>{{ al.alertname or "Alert" }}</strong></td>
        <td><code>{{ al.severity or "" }}</code></td>
        <td><code>{{ al.app or "" }}</code></td>
        <td>{{ al.state or "" }} {{ al.startsAt or "" }}</td>
      </tr>
      {% else %}
      <tr><td colspan="4">No active alerts firing.</td></tr>
      {% endfor %}
    </tbody>
  </table>

  <h2>Recent Reports &amp; Security Summaries</h2>
  <table>
    <thead><tr><th>Type</th><th>File</th></tr></thead>
    <tbody>
      {% for r in overview.reports %}
      <tr><td><code>{{ r.kind }}</code></td><td><code>{{ r.name }}</code></td></tr>
      {% else %}
      <tr><td colspan="2">No reports generated yet. Run <code>appops test</code> or <code>appops security-scan</code>.</td></tr>
      {% endfor %}
    </tbody>
  </table>
</body>
</html>
"""


def build_overview(config_path: str | Path, root_dir: str | Path) -> dict[str, Any]:
    """Assemble live AppOps UI overview payload without exposing sensitive secrets."""
    root = Path(root_dir).resolve()
    cfg = load_and_validate_config(config_path, resolve_dns=False)
    ports = cfg.get("ports", {})
    grafana_port = int(ports.get("grafana", 3000))
    prom_port = int(ports.get("prometheus", 9090))

    status = get_status(cfg, root)
    probe_map = status.get("probes", {})

    apps_view: list[dict[str, Any]] = []
    for app in cfg.get("applications", []):
        sre = evaluate_app_sre(app, prom_port=prom_port)
        pinfo = probe_map.get(app["name"], {})
        up_val = pinfo.get("up")
        if up_val is None and sre.get("latest_probe_up") is not None:
            up_val = sre["latest_probe_up"] == 1.0
        dash_url = (
            f"http://127.0.0.1:{grafana_port}/d/appops-overview?"
            + urllib.parse.urlencode({"var-app": app["name"]})
        )
        apps_view.append(
            {
                "name": app["name"],
                "type": app.get("type", "website"),
                "connection_mode": app.get("mode", "url"),
                "target_scope": app.get("target_scope", "public"),
                "redacted_url": redact_url(app["base_url"]),
                "probe_up": up_val,
                "avg_latency_ms_15m": pinfo.get("latency_ms", sre.get("avg_latency_ms_15m")),
                "sli_percent": sre.get("sli_percent"),
                "error_budget_remaining_percent": sre.get("error_budget_remaining_percent"),
                "burn_rate": sre.get("burn_rate"),
                "grafana_url": dash_url,
            }
        )

    reports: list[dict[str, str]] = []
    for kind, sub in (("test/sre", ".appops/reports"), ("security", ".appops/security")):
        d = root / sub
        if d.exists():
            for p in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True)[:10]:
                if p.is_file():
                    reports.append({"kind": kind, "name": p.name})

    return {
        "project": cfg.get("project", "appops-workspace"),
        "ports": ports,
        "apps": apps_view,
        "containers": status.get("containers", []),
        "active_alerts": status.get("active_alerts", []),
        "reports": reports[:15],
    }


def create_ui_app(config_path: str | Path, root_dir: str | Path) -> Flask:
    """Create the local-only Flask Control UI app."""
    app = Flask(__name__)
    cfg_path = Path(config_path).resolve()
    root = Path(root_dir).resolve()

    @app.after_request
    def _security_headers(resp):  # type: ignore[no-untyped-def]
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        return resp

    @app.get("/health")
    def health():  # type: ignore[no-untyped-def]
        return jsonify({"status": "ok", "service": "appops-control-ui"})

    @app.get("/api/overview")
    def api_overview():  # type: ignore[no-untyped-def]
        try:
            return jsonify(build_overview(cfg_path, root))
        except Exception as exc:  # noqa: BLE001
            return jsonify({"error": str(exc)}), 400

    @app.get("/")
    def index():  # type: ignore[no-untyped-def]
        try:
            overview = build_overview(cfg_path, root)
        except Exception as exc:  # noqa: BLE001
            return render_template_string("<h1>AppOps Configuration Error</h1><p>{{ err }}</p>", err=str(exc)), 400
        return render_template_string(_INDEX_HTML, overview=overview)

    return app
