"""Smoke, functional API, browser availability, and bounded k6 performance tests."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from appops.security.ssrf import SSRFError, redact_headers, redact_url, safe_http_request, validate_target_url

ENV_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

LOAD_PROFILES: dict[str, dict[str, Any]] = {
    "baseline": {"vus": 2, "duration": "10s", "p95_ms": 1000, "err_rate": 0.05, "requires_stress_ack": False},
    "small": {"vus": 5, "duration": "15s", "p95_ms": 1500, "err_rate": 0.05, "requires_stress_ack": False},
    "moderate": {"vus": 15, "duration": "15s", "p95_ms": 2000, "err_rate": 0.05, "requires_stress_ack": False},
    "stress": {"vus": 30, "duration": "15s", "p95_ms": 3000, "err_rate": 0.10, "requires_stress_ack": True},
}


class TestExecutionError(ValueError):
    """Raised when a test configuration or authorization check fails."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resolve_header_env_vars(headers: dict[str, str] | None, *, env: dict[str, str] | None = None) -> tuple[dict[str, str], list[str]]:
    """Expand ${VAR} placeholders from process env while tracking secret values for redaction."""
    if not headers:
        return {}, []
    source_env = env if env is not None else os.environ
    resolved: dict[str, str] = {}
    secrets: list[str] = []
    for k, v in headers.items():
        val = str(v)

        def _repl(match: re.Match[str]) -> str:
            var_name = match.group(1)
            secret = source_env.get(var_name, "")
            if secret:
                secrets.append(secret)
            return secret

        resolved[str(k)] = ENV_VAR_RE.sub(_repl, val)
    return resolved, secrets


def _redact_text(text: str, secrets: list[str]) -> str:
    out = text
    for sec in secrets:
        if sec and len(sec) >= 4:
            out = out.replace(sec, "[REDACTED]")
    return out


def _join_url(base_url: str, path: str) -> str:
    if path.startswith("http://") or path.startswith("https://"):
        return path
    base = base_url.rstrip("/")
    rel = path if path.startswith("/") else f"/{path}"
    return f"{base}{rel}"


def run_smoke_test(app: dict[str, Any], *, resolver: Any = None) -> dict[str, Any]:
    """Run safe HTTP health and optional keyword smoke checks for one app."""
    started = _utc_now_iso()
    t0 = time.perf_counter()
    target_url = _join_url(app["base_url"], app.get("health_path", "/"))
    expected_codes = [int(c) for c in app.get("expected_status", [200])]
    timeout = float(app.get("timeout_seconds", 5))
    keyword = app.get("keyword", "")
    headers, secrets = _resolve_header_env_vars(app.get("headers"))

    checks: list[dict[str, Any]] = []
    status_code: int | None = None
    error_msg = ""
    passed = False

    try:
        resp = safe_http_request(
            target_url,
            method="GET",
            headers=headers,
            target_scope=app.get("target_scope", "public"),
            timeout=timeout,
            max_redirects=5,
            max_bytes=524_288,
            resolver=resolver,
        )
        status_code = resp["status"]
        body_text = str(resp.get("body", ""))
        status_ok = status_code in expected_codes
        checks.append(
            {
                "name": "http_status",
                "passed": status_ok,
                "expected": expected_codes,
                "actual": status_code,
            }
        )
        keyword_ok = True
        if keyword:
            keyword_ok = keyword in body_text
            checks.append(
                {
                    "name": "response_keyword",
                    "passed": keyword_ok,
                    "expected": keyword,
                    "actual": "found" if keyword_ok else "missing",
                }
            )
        passed = status_ok and keyword_ok
    except Exception as exc:  # noqa: BLE001
        error_msg = _redact_text(str(exc), secrets)
        checks.append({"name": "http_request", "passed": False, "error": error_msg})

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "app": app["name"],
        "test_type": "smoke",
        "target": redact_url(target_url),
        "started_at": started,
        "finished_at": _utc_now_iso(),
        "passed": passed,
        "status_code": status_code,
        "latency_ms": duration_ms,
        "checks": checks,
        "error": error_msg,
        "recommendations": [] if passed else [
            "Verify the target application process is running and reachable from AppOps.",
            f"Confirm health endpoint returns one of {expected_codes}.",
        ],
    }


def run_functional_tests(app: dict[str, Any], cases: list[dict[str, Any]] | None = None, *, resolver: Any = None) -> dict[str, Any]:
    """Run declarative HTTP functional/API checks with secret redaction."""
    started = _utc_now_iso()
    t0 = time.perf_counter()
    configured_cases = cases if cases is not None else app.get("tests", [])
    if not configured_cases:
        # Default functional suite verifies configured health route cleanly.
        configured_cases = [
            {
                "name": "default-health-check",
                "method": "GET",
                "path": app.get("health_path", "/"),
                "expected_status": app.get("expected_status", [200])[0],
            }
        ]

    case_results: list[dict[str, Any]] = []
    all_passed = True
    latencies: list[float] = []

    for idx, case in enumerate(configured_cases, start=1):
        case_name = str(case.get("name", f"case-{idx}"))
        method = str(case.get("method", "GET")).upper()
        url = _join_url(app["base_url"], str(case.get("path", "/")))
        expected_status = int(case.get("expected_status", 200))
        raw_headers = {**(app.get("headers") or {}), **(case.get("headers") or {})}
        headers, secrets = _resolve_header_env_vars(raw_headers)

        body_bytes: bytes | None = None
        if "json" in case and case["json"] is not None:
            body_bytes = json.dumps(case["json"]).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif "body" in case and case["body"] is not None:
            body_bytes = str(case["body"]).encode("utf-8")

        c_t0 = time.perf_counter()
        c_passed = False
        c_status: int | None = None
        c_error = ""
        try:
            resp = safe_http_request(
                url,
                method=method,
                headers=headers,
                body=body_bytes,
                target_scope=app.get("target_scope", "public"),
                timeout=float(app.get("timeout_seconds", 5)),
                resolver=resolver,
            )
            c_status = resp["status"]
            text = str(resp.get("body", ""))
            c_passed = c_status == expected_status

            if c_passed and case.get("expect_substring"):
                if str(case["expect_substring"]) not in text:
                    c_passed = False
                    c_error = f"Expected substring {case['expect_substring']!r} not found"

            if c_passed and case.get("expect_json_keys"):
                parsed = json.loads(text)
                missing = [k for k in case["expect_json_keys"] if k not in parsed]
                if missing:
                    c_passed = False
                    c_error = f"Missing JSON keys: {missing}"
        except Exception as exc:  # noqa: BLE001
            c_error = _redact_text(str(exc), secrets)
            c_passed = False

        c_ms = round((time.perf_counter() - c_t0) * 1000.0, 2)
        latencies.append(c_ms)
        if not c_passed:
            all_passed = False
        safe_headers_sent = {
            k: _redact_text(v, secrets)
            for k, v in redact_headers(headers).items()
        }
        case_results.append(
            {
                "name": case_name,
                "method": method,
                "target": redact_url(url),
                "headers_sent": safe_headers_sent,
                "expected_status": expected_status,
                "actual_status": c_status,
                "latency_ms": c_ms,
                "passed": c_passed,
                "error": c_error,
            }
        )

    avg_ms = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    return {
        "app": app["name"],
        "test_type": "functional",
        "target": redact_url(app["base_url"]),
        "started_at": started,
        "finished_at": _utc_now_iso(),
        "passed": all_passed,
        "latency_ms": avg_ms,
        "cases": case_results,
        "error": "" if all_passed else "One or more functional assertions failed.",
        "recommendations": [] if all_passed else [
            "Inspect failing endpoints and expected payload/status definitions in appops.yaml."
        ],
    }


def check_browser_capability() -> dict[str, Any]:
    """Detect whether headless browser testing (Playwright) is locally installed."""
    try:
        import playwright  # type: ignore # noqa: F401
        return {"available": True, "engine": "playwright"}
    except ImportError:
        return {
            "available": False,
            "engine": "none",
            "reason": (
                "Playwright is not installed in .venv and grafana/k6:2.4.0 does not bundle Chromium. "
                "Browser testing is reported honestly as skipped."
            ),
        }


def run_browser_test(app: dict[str, Any]) -> dict[str, Any]:
    """Execute Playwright page check if available, otherwise return honest skipped result."""
    started = _utc_now_iso()
    target_url = _join_url(app["base_url"], app.get("health_path", "/"))
    try:
        validate_target_url(target_url, target_scope=app.get("target_scope", "public"))
    except SSRFError as exc:
        return {
            "app": app["name"],
            "test_type": "browser",
            "target": redact_url(target_url),
            "started_at": started,
            "finished_at": _utc_now_iso(),
            "passed": False,
            "status": "failed",
            "error": str(exc),
        }

    cap = check_browser_capability()
    if not cap["available"]:
        return {
            "app": app["name"],
            "test_type": "browser",
            "target": redact_url(target_url),
            "started_at": started,
            "finished_at": _utc_now_iso(),
            "passed": False,
            "status": "skipped",
            "latency_ms": 0.0,
            "error": cap["reason"],
            "recommendations": [
                "Optional: install 'playwright' and run 'playwright install chromium' for real browser tests."
            ],
        }

    t0 = time.perf_counter()
    from playwright.sync_api import sync_playwright  # type: ignore

    console_errors: list[str] = []
    title = ""
    status_code: int | None = None
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.on("pageerror", lambda err: console_errors.append(str(err)))
            resp = page.goto(target_url, wait_until="domcontentloaded", timeout=10000)
            status_code = resp.status if resp else None
            title = page.title()
        finally:
            browser.close()

    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    passed = (status_code is not None and status_code < 400) and len(console_errors) == 0
    return {
        "app": app["name"],
        "test_type": "browser",
        "target": redact_url(target_url),
        "started_at": started,
        "finished_at": _utc_now_iso(),
        "passed": passed,
        "status": "passed" if passed else "failed",
        "status_code": status_code,
        "title": title,
        "console_errors": console_errors,
        "latency_ms": latency_ms,
        "error": "; ".join(console_errors),
    }


def _rewrite_for_container(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    if host in {"127.0.0.1", "localhost", "::1"}:
        port_part = f":{parsed.port}" if parsed.port else ""
        netloc = f"host.docker.internal{port_part}"
        return urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, ""))
    return url


def run_k6_load_test(
    app: dict[str, Any],
    root_dir: str | Path,
    *,
    profile: str = "baseline",
    acknowledge_authorization: bool = False,
) -> dict[str, Any]:
    """Run a bounded k6 load test using grafana/k6:2.4.0 with safety & auth gates."""
    if profile not in LOAD_PROFILES:
        raise TestExecutionError(f"Unknown load profile {profile!r}. Choose one of: {', '.join(LOAD_PROFILES)}")

    spec = LOAD_PROFILES[profile]
    scope = app.get("target_scope", "public")

    if scope == "public" and not acknowledge_authorization and not app.get("public_load_test_authorized"):
        raise TestExecutionError(
            "Public targets require --acknowledge-authorization before running any k6 load test. "
            "Without explicit authorization, use 'appops test --type smoke' for low-rate checks."
        )
    if spec["requires_stress_ack"] and not acknowledge_authorization:
        raise TestExecutionError(
            "The 'stress' profile requires explicit --acknowledge-authorization confirmation."
        )

    target_url = _join_url(app["base_url"], app.get("health_path", "/"))
    validate_target_url(target_url, target_scope=scope, connection_mode=app.get("mode", "url"))

    if not shutil.which("docker"):
        raise TestExecutionError("Docker CLI not found; required to execute grafana/k6:2.4.0 container.")

    root = Path(root_dir).resolve()
    work_dir = root / ".appops" / "k6-work"
    work_dir.mkdir(parents=True, exist_ok=True)
    container_url = _rewrite_for_container(target_url)
    expected = [int(c) for c in app.get("expected_status", [200])]

    script_path = work_dir / f"{app['name']}-{profile}.js"
    summary_path = work_dir / f"{app['name']}-{profile}-summary.json"
    if summary_path.exists():
        summary_path.unlink()

    js_source = (
        "import http from 'k6/http';\n"
        "import { check, sleep } from 'k6';\n"
        "export const options = {\n"
        f"  vus: {spec['vus']},\n"
        f"  duration: '{spec['duration']}',\n"
        "  thresholds: {\n"
        f"    http_req_failed: ['rate<{spec['err_rate']}'],\n"
        f"    http_req_duration: ['p(95)<{spec['p95_ms']}'],\n"
        "  },\n"
        "};\n"
        "export default function () {\n"
        f"  const res = http.get('{container_url}');\n"
        f"  check(res, {{ 'expected status': (r) => {json.dumps(expected)}.includes(r.status) }});\n"
        "  sleep(0.2);\n"
        "}\n"
    )
    script_path.write_text(js_source, encoding="utf-8")

    started = _utc_now_iso()
    cmd = [
        "docker",
        "run",
        "--rm",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--memory=256m",
        "--cpus=0.5",
        "--add-host=host.docker.internal:host-gateway",
        "-v",
        f"{work_dir}:/work",
        "grafana/k6:2.4.0",
        "run",
        f"/work/{script_path.name}",
        "--summary-export",
        f"/work/{summary_path.name}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    finished = _utc_now_iso()

    metrics_summary: dict[str, Any] = {}
    if summary_path.exists():
        raw_summary = json.loads(summary_path.read_text(encoding="utf-8"))
        m = raw_summary.get("metrics", {})
        reqs = m.get("http_reqs", {})
        failed = m.get("http_req_failed", {})
        dur = m.get("http_req_duration", {})
        metrics_summary = {
            "requests": reqs.get("count", 0),
            "rps": round(float(reqs.get("rate", 0.0)), 2),
            "failed_rate": round(float(failed.get("value", 0.0)), 4),
            "avg_ms": round(float(dur.get("avg", 0.0)), 2),
            "p95_ms": round(float(dur.get("p(95)", 0.0)), 2),
            "max_ms": round(float(dur.get("max", 0.0)), 2),
        }

    passed = proc.returncode == 0
    return {
        "app": app["name"],
        "test_type": f"load:{profile}",
        "target": redact_url(target_url),
        "started_at": started,
        "finished_at": finished,
        "passed": passed,
        "vus": spec["vus"],
        "duration": spec["duration"],
        "thresholds": {"p95_ms": spec["p95_ms"], "max_error_rate": spec["err_rate"]},
        "metrics": metrics_summary,
        "latency_ms": metrics_summary.get("p95_ms", 0.0),
        "exit_code": proc.returncode,
        "error": "" if passed else (proc.stderr.strip() or f"k6 exited with code {proc.returncode}"),
        "recommendations": [] if passed else [
            "Review p95 latency and failed request rate; check app CPU/memory and Gunicorn threads."
        ],
    }


def write_test_reports(results: list[dict[str, Any]], root_dir: str | Path, *, name_prefix: str = "appops-report") -> dict[str, Path]:
    """Write JSON and HTML test reports to .appops/reports/ with HTML escaping."""
    root = Path(root_dir).resolve()
    report_dir = root / ".appops" / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    json_path = report_dir / f"{name_prefix}-{stamp}.json"
    html_path = report_dir / f"{name_prefix}-{stamp}.html"

    summary = {
        "generated_at": _utc_now_iso(),
        "total": len(results),
        "passed": sum(1 for r in results if r.get("passed")),
        "failed": sum(1 for r in results if not r.get("passed") and r.get("status") != "skipped"),
        "skipped": sum(1 for r in results if r.get("status") == "skipped"),
        "results": results,
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    rows: list[str] = []
    for r in results:
        status_label = r.get("status") or ("PASS" if r.get("passed") else "FAIL")
        css = "pass" if r.get("passed") else ("skip" if status_label == "skipped" else "fail")
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(r.get('app', '')))}</td>"
            f"<td>{html.escape(str(r.get('test_type', '')))}</td>"
            f"<td>{html.escape(str(r.get('target', '')))}</td>"
            f"<td class='{css}'>{html.escape(status_label.upper())}</td>"
            f"<td>{html.escape(str(r.get('latency_ms', '')))} ms</td>"
            f"<td>{html.escape(str(r.get('started_at', '')))}</td>"
            f"<td>{html.escape(str(r.get('error', '')))}</td>"
            "</tr>"
        )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>AppOps Local Test Report</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 2rem; background: #0f172a; color: #e2e8f0; }}
    h1 {{ color: #38bdf8; }}
    .cards {{ display: flex; gap: 1rem; margin: 1rem 0; }}
    .card {{ background: #1e293b; padding: 1rem 1.25rem; border-radius: 8px; border: 1px solid #334155; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 1.5rem; background: #1e293b; }}
    th, td {{ padding: 0.75rem; border-bottom: 1px solid #334155; text-align: left; font-size: 0.9rem; }}
    th {{ background: #0f172a; color: #94a3b8; }}
    .pass {{ color: #4ade80; font-weight: 700; }}
    .fail {{ color: #f87171; font-weight: 700; }}
    .skip {{ color: #fbbf24; font-weight: 700; }}
  </style>
</head>
<body>
  <h1>AppOps Local — Test Report</h1>
  <p>Generated at {html.escape(summary['generated_at'])}</p>
  <div class="cards">
    <div class="card">Total: <strong>{summary['total']}</strong></div>
    <div class="card pass">Passed: <strong>{summary['passed']}</strong></div>
    <div class="card fail">Failed: <strong>{summary['failed']}</strong></div>
    <div class="card skip">Skipped: <strong>{summary['skipped']}</strong></div>
  </div>
  <table>
    <thead>
      <tr><th>Application</th><th>Type</th><th>Target</th><th>Result</th><th>Latency</th><th>Started</th><th>Notes</th></tr>
    </thead>
    <tbody>
      {''.join(rows)}
    </tbody>
  </table>
</body>
</html>
"""
    html_path.write_text(html_doc, encoding="utf-8")
    return {"json": json_path, "html": html_path}
