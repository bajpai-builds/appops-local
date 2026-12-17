"""AppOps Local CLI — Monitor. Test. Understand. Improve."""

from __future__ import annotations

import json
import sys
import webbrowser
from pathlib import Path
from typing import Any

import click

from appops import __version__
from appops.config.schema import (
    ConfigError,
    default_config,
    load_and_validate_config,
    save_config,
    validate_app_entry,
)
from appops.connectors.guides import render_integration_guide
from appops.core.generator import generate_runtime_artifacts
from appops.core.runtime import appops_down, appops_up, get_status, query_logs, run_doctor
from appops.security.scanner import run_security_scans
from appops.security.ssrf import redact_url
from appops.sre.engine import evaluate_app_sre, generate_reliability_report
from appops.testing.runner import (
    TestExecutionError,
    run_browser_test,
    run_functional_tests,
    run_k6_load_test,
    run_smoke_test,
    write_test_reports,
)
from appops.ui.server import create_ui_app


def _root_from_config(config_path: Path) -> Path:
    return config_path.resolve().parent


def _load_or_fail(config_path: Path, *, resolve_dns: bool = False) -> dict[str, Any]:
    try:
        return load_and_validate_config(config_path, resolve_dns=resolve_dns)
    except (FileNotFoundError, ConfigError) as exc:
        raise click.ClickException(str(exc)) from exc


def _select_apps(cfg: dict[str, Any], app_name: str | None) -> list[dict[str, Any]]:
    apps = cfg.get("applications", [])
    if not app_name:
        return apps
    selected = [a for a in apps if a["name"] == app_name]
    if not selected:
        raise click.ClickException(f"Application {app_name!r} not found in config.")
    return selected


@click.group(help="AppOps Local — Free, local-first application monitoring and testing platform.")
@click.version_option(__version__, prog_name="appops")
@click.option(
    "--config",
    "config_file",
    default="appops.yaml",
    show_default=True,
    type=click.Path(dir_okay=False, path_type=Path),
    help="Path to declarative appops.yaml configuration.",
)
@click.pass_context
def cli(ctx: click.Context, config_file: Path) -> None:
    ctx.ensure_object(dict)
    ctx.obj["config_path"] = config_file


@cli.command(help="Check prerequisites, system resources, Docker availability, and ports.")
@click.option("--strict", is_flag=True, help="Exit non-zero if Docker is unavailable or ports are occupied.")
@click.pass_context
def doctor(ctx: click.Context, strict: bool) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = None
    if cfg_path.exists():
        cfg = load_and_validate_config(cfg_path, resolve_dns=False)
    report = run_doctor(cfg, _root_from_config(cfg_path))
    click.echo(f"OS: {report['os']} | Python: {report['python']}")
    click.echo(f"CPU cores: {report['cpu_cores']} | Disk free: {report['disk_free_gb']} GB")
    click.echo(f"Docker CLI: {report['docker_version']}")
    click.echo(f"Compose:    {report['compose_version']} | Daemon running: {report['docker_daemon_running']}")
    click.echo(f"Git:        {report['git_version']}")
    if report["busy_ports"]:
        click.echo("Port conflicts on 127.0.0.1:")
        for svc, port_num in report["busy_ports"].items():
            click.echo(f"  - {svc:14s} :{port_num:<5d} -> IN USE")
    else:
        click.echo("Port check (127.0.0.1): all AppOps ports free")
    click.echo(f"Ready for basic monitoring: {report['ready_for_basic']}")
    if strict and (not report["ready_for_basic"] or bool(report["busy_ports"])):
        sys.exit(1)


@cli.command(help="Create appops.yaml using an interactive setup wizard or --non-interactive flags.")
@click.option("--non-interactive", is_flag=True, help="Skip prompts and use CLI flags/defaults.")
@click.option("--force", is_flag=True, help="Overwrite an existing appops.yaml.")
@click.option("--project", default="appops-workspace", show_default=True)
@click.option("--name", "app_name", default="", help="Initial application name (optional).")
@click.option("--type", "app_type", default="flask", show_default=True)
@click.option("--mode", "connection_mode", type=click.Choice(["url", "docker", "instrumented"]), default="url")
@click.option("--url", "base_url", default="", help="Base URL for initial app (e.g. http://127.0.0.1:8000).")
@click.option("--scope", "target_scope", type=click.Choice(["local", "public"]), default="local")
@click.option("--health-path", default="/health", show_default=True)
@click.option("--metrics-path", default="", help="Prometheus /metrics path if exposed.")
@click.option("--enable-logs/--no-enable-logs", default=False)
@click.option("--enable-tracing/--no-enable-tracing", default=False)
@click.pass_context
def init(
    ctx: click.Context,
    non_interactive: bool,
    force: bool,
    project: str,
    app_name: str,
    app_type: str,
    connection_mode: str,
    base_url: str,
    target_scope: str,
    health_path: str,
    metrics_path: str,
    enable_logs: bool,
    enable_tracing: bool,
) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    if cfg_path.exists() and not force:
        raise click.ClickException(f"{cfg_path} already exists. Re-run with --force or use 'appops add'.")

    if not non_interactive:
        project = click.prompt("Project / workspace name", default=project)
        if click.confirm("Register your first application now?", default=True):
            app_name = click.prompt("1. Application name (lowercase letters/numbers/hyphens)", default=app_name or "demo-app")
            app_type = click.prompt("2. Application type (flask, nodejs, nextjs, spring-boot, dotnet, go, website)", default=app_type)
            connection_mode = click.prompt("3. Connection mode", type=click.Choice(["url", "docker", "instrumented"]), default=connection_mode)
            target_scope = click.prompt("4. Target scope", type=click.Choice(["local", "public"]), default=target_scope)
            base_url = click.prompt("5. Base URL", default=base_url or "http://127.0.0.1:8000")
            health_path = click.prompt("6. Health check path", default=health_path)
            metrics_path = click.prompt("7. Prometheus /metrics path (blank to skip)", default=metrics_path)
            enable_logs = click.confirm("8. Enable centralized Loki/Alloy logging?", default=enable_logs)
            enable_tracing = click.confirm("9. Enable OpenTelemetry/Tempo tracing?", default=enable_tracing)

    cfg = default_config(project=project)
    cfg["modules"]["metrics"] = bool(metrics_path)
    cfg["modules"]["logs"] = bool(enable_logs)
    cfg["modules"]["tracing"] = bool(enable_tracing)

    if app_name and base_url:
        raw_app = {
            "name": app_name,
            "type": app_type,
            "mode": connection_mode,
            "target_scope": target_scope,
            "base_url": base_url,
            "health_path": health_path,
            "metrics_path": metrics_path or None,
            "otel": {"enabled": bool(enable_tracing), "service_name": app_name},
        }
        try:
            validated_app = validate_app_entry(raw_app, resolve_dns=False)
        except ConfigError as exc:
            raise click.ClickException(str(exc)) from exc
        cfg["applications"].append(validated_app)

    save_config(cfg, cfg_path)
    click.echo(f"Created {cfg_path} with {len(cfg['applications'])} application(s).")


@cli.command(help="Register a new application in appops.yaml.")
@click.option("--name", required=True, help="Unique application identifier.")
@click.option("--type", "app_type", default="website", show_default=True)
@click.option("--mode", "connection_mode", type=click.Choice(["url", "docker", "instrumented"]), default="url", show_default=True)
@click.option("--url", "base_url", required=True, help="HTTP/HTTPS base URL.")
@click.option("--scope", "target_scope", type=click.Choice(["local", "public"]), default="public", show_default=True)
@click.option("--health-path", default="/", show_default=True)
@click.option("--metrics-path", default="", help="Optional Prometheus /metrics path.")
@click.option("--expected-status", default="200", show_default=True, help="Comma-separated expected HTTP status codes.")
@click.option("--keyword", default="", help="Optional substring expected in health response.")
@click.option("--interval", default=15, show_default=True, type=int)
@click.option("--timeout", default=5, show_default=True, type=int)
@click.option("--slo", default=0.99, show_default=True, type=float, help="Training availability SLO ratio (e.g. 0.99).")
@click.option("--logs/--no-logs", default=False)
@click.option("--tracing/--no-tracing", default=False)
@click.option("--docker-network", default="", help="Optional Docker Compose network name.")
@click.option("--docker-service", default="", help="Optional Docker Compose service name for container DNS.")
@click.option("--skip-dns-check", is_flag=True, help="Validate URL syntax without live DNS lookup (offline mode).")
@click.pass_context
def add(
    ctx: click.Context,
    name: str,
    app_type: str,
    connection_mode: str,
    base_url: str,
    target_scope: str,
    health_path: str,
    metrics_path: str,
    expected_status: str,
    keyword: str,
    interval: int,
    timeout: int,
    slo: float,
    logs: bool,
    tracing: bool,
    docker_network: str,
    docker_service: str,
    skip_dns_check: bool,
) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path, resolve_dns=False)
    if any(a["name"] == name for a in cfg.get("applications", [])):
        raise click.ClickException(f"Application {name!r} already exists in {cfg_path}.")

    codes = [int(c.strip()) for c in expected_status.split(",") if c.strip()]
    avail_ratio = slo / 100.0 if slo > 1.0 else slo
    raw_app = {
        "name": name,
        "type": app_type,
        "mode": connection_mode,
        "target_scope": target_scope,
        "base_url": base_url,
        "health_path": health_path,
        "metrics_path": metrics_path or None,
        "expected_status": codes,
        "keyword": keyword or None,
        "interval_seconds": interval,
        "timeout_seconds": timeout,
        "slo": {"availability_target": avail_ratio, "window_days": 7, "latency_p95_ms": 500},
        "otel": {"enabled": bool(tracing), "service_name": name},
        "docker": {
            "network": docker_network or None,
            "service_name": docker_service or None,
        },
    }
    try:
        validated = validate_app_entry(raw_app, resolve_dns=not skip_dns_check)
    except ConfigError as exc:
        raise click.ClickException(str(exc)) from exc

    cfg.setdefault("applications", []).append(validated)
    if metrics_path:
        cfg["modules"]["metrics"] = True
    if logs:
        cfg["modules"]["logs"] = True
    if tracing:
        cfg["modules"]["tracing"] = True
    save_config(cfg, cfg_path)
    if (_root_from_config(cfg_path) / ".appops").exists():
        generate_runtime_artifacts(cfg, _root_from_config(cfg_path))
    click.echo(f"Added {validated['name']} ({redact_url(validated['base_url'])}) to {cfg_path}.")


@cli.command("list", help="List connected applications (with sensitive URL parts redacted).")
@click.pass_context
def list_apps(ctx: click.Context) -> None:
    cfg = _load_or_fail(ctx.obj["config_path"])
    apps = cfg.get("applications", [])
    if not apps:
        click.echo("No applications registered. Use 'appops add' to connect one.")
        return
    for a in apps:
        click.echo(
            f"- {a['name']:18s} | mode={a['mode']:12s} | scope={a['target_scope']:6s} "
            f"| url={redact_url(a['base_url'])}{a.get('health_path', '/')}"
        )


@cli.command(help="Show live container, synthetic probe, alert, and training SLO status.")
@click.option("--json", "as_json", is_flag=True, help="Output status as JSON.")
@click.pass_context
def status(ctx: click.Context, as_json: bool) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    st = get_status(cfg, _root_from_config(cfg_path))
    prom_port = int(cfg.get("ports", {}).get("prometheus", 9090))
    sre_rows = [evaluate_app_sre(app, prom_port=prom_port) for app in cfg.get("applications", [])]

    if as_json:
        click.echo(json.dumps({"status": st, "sre": sre_rows}, indent=2))
        return

    click.echo(f"Containers ({len(st['containers'])}):")
    for c in st["containers"]:
        click.echo(f"  - {c['name']:28s} {c['status']}")
    click.echo("Synthetic Probes & SRE:")
    probe_map = st.get("probes", {})
    for row in sre_rows:
        pinfo = probe_map.get(row["app"], {})
        up = pinfo.get("up")
        if up is None and row["latest_probe_up"] is not None:
            up = row["latest_probe_up"] == 1.0
        state_str = "UP" if up is True else ("DOWN" if up is False else "UNKNOWN")
        lat = pinfo.get("latency_ms", row["avg_latency_ms_15m"])
        click.echo(
            f"  - {row['app']:18s} health={state_str:7s} latency={lat}ms "
            f"sli_15m={row['sli_percent']}% budget_rem={row['error_budget_remaining_percent']}%"
        )
    click.echo(f"Active Alerts: {len(st['active_alerts'])}")
    for al in st["active_alerts"]:
        click.echo(f"  - [{al.get('severity', '')}] {al.get('alertname', '')} ({al.get('app', '')}) state={al.get('state', '')}")


@cli.command(help="Generate runtime configs and start AppOps Local monitoring containers.")
@click.option("--profile", "extra_profiles", multiple=True, help="Additional Compose profiles (logs, tracing, testing).")
@click.pass_context
def up(ctx: click.Context, extra_profiles: tuple[str, ...]) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    try:
        res = appops_up(cfg, _root_from_config(cfg_path), extra_profiles=extra_profiles)
    except Exception as exc:  # noqa: BLE001
        raise click.ClickException(str(exc)) from exc
    click.echo(f"AppOps Local started (profiles: {', '.join(res['profiles'])}).")
    ports = cfg.get("ports", {})
    click.echo(f"  Grafana:      http://127.0.0.1:{ports.get('grafana', 3000)}")
    click.echo(f"  Prometheus:   http://127.0.0.1:{ports.get('prometheus', 9090)}")
    click.echo(f"  Alertmanager: http://127.0.0.1:{ports.get('alertmanager', 9093)}")


@cli.command(help="Stop AppOps-managed containers without touching connected applications.")
@click.option("--purge-volumes", is_flag=True, help="Also remove AppOps monitoring volumes (requires --yes).")
@click.option("--yes", is_flag=True, help="Confirm destructive volume purge.")
@click.pass_context
def down(ctx: click.Context, purge_volumes: bool, yes: bool) -> None:
    if purge_volumes and not yes:
        raise click.ClickException("Refusing to purge volumes without --yes.")
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    try:
        appops_down(cfg, _root_from_config(cfg_path), purge=purge_volumes)
    except Exception as exc:  # noqa: BLE001
        raise click.ClickException(str(exc)) from exc
    click.echo("AppOps-managed services stopped cleanly. Connected apps and appops.yaml remain untouched.")


@cli.command(help="Run smoke, functional, or browser checks and generate JSON/HTML reports.")
@click.option("--app", "app_name", default=None, help="Target a single app from appops.yaml.")
@click.option("--type", "test_type", type=click.Choice(["smoke", "functional", "browser", "all"]), default="smoke", show_default=True)
@click.pass_context
def test(ctx: click.Context, app_name: str | None, test_type: str) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    targets = _select_apps(cfg, app_name)
    if not targets:
        raise click.ClickException("No applications configured. Add one first with 'appops add'.")

    results: list[dict[str, Any]] = []
    for a in targets:
        if test_type in ("smoke", "all"):
            results.append(run_smoke_test(a))
        if test_type in ("functional", "all"):
            results.append(run_functional_tests(a))
        if test_type in ("browser", "all"):
            results.append(run_browser_test(a))

    paths = write_test_reports(results, _root_from_config(cfg_path), name_prefix="appops-test")
    failed = False
    for r in results:
        tag = "SKIP" if r.get("status") == "skipped" else ("PASS" if r.get("passed") else "FAIL")
        if tag == "FAIL":
            failed = True
        click.echo(f"[{tag}] {r['app']} ({r['test_type']}) -> {r.get('latency_ms', 0)} ms {r.get('error', '')}")
    click.echo(f"Reports written: {paths['json']} | {paths['html']}")
    if failed:
        sys.exit(1)


@cli.command("load-test", help="Run a bounded k6 performance test against a configured application.")
@click.option("--app", "app_name", required=True, help="Configured app name.")
@click.option("--profile", type=click.Choice(["baseline", "small", "moderate", "stress"]), default="baseline", show_default=True)
@click.option("--acknowledge-authorization", is_flag=True, help="Required for public targets or the 'stress' profile.")
@click.pass_context
def load_test(ctx: click.Context, app_name: str, profile: str, acknowledge_authorization: bool) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    target = _select_apps(cfg, app_name)[0]
    try:
        res = run_k6_load_test(
            target,
            _root_from_config(cfg_path),
            profile=profile,
            acknowledge_authorization=acknowledge_authorization,
        )
    except TestExecutionError as exc:
        raise click.ClickException(str(exc)) from exc

    paths = write_test_reports([res], _root_from_config(cfg_path), name_prefix=f"k6-{app_name}-{profile}")
    click.echo(f"k6 {profile}: passed={res['passed']} metrics={json.dumps(res.get('metrics', {}))}")
    click.echo(f"Report: {paths['html']}")
    if not res["passed"]:
        sys.exit(1)


@cli.command(help="Query recent centralized logs from Loki.")
@click.option("--service", default=None, help="Filter by service_name label.")
@click.option("--level", default=None, help="Case-insensitive level/substring filter.")
@click.option("--trace-id", default=None, help="Filter by trace_id.")
@click.option("--limit", default=25, show_default=True, type=int)
@click.pass_context
def logs(ctx: click.Context, service: str | None, level: str | None, trace_id: str | None, limit: int) -> None:
    cfg = _load_or_fail(ctx.obj["config_path"])
    lines = query_logs(cfg, service=service, level=level, trace_id=trace_id, limit=limit)
    if not lines:
        click.echo("No matching log entries found (ensure Loki & Alloy are running with '--profile logs').")
        return
    for line in lines:
        click.echo(line)


@cli.command(help="Show or open the local Grafana AppOps Overview dashboard.")
@click.option("--open", "open_browser", is_flag=True, help="Open the dashboard in your default browser.")
@click.pass_context
def dashboard(ctx: click.Context, open_browser: bool) -> None:
    cfg = _load_or_fail(ctx.obj["config_path"])
    port = int(cfg.get("ports", {}).get("grafana", 3000))
    url = f"http://127.0.0.1:{port}/d/appops-overview"
    click.echo(f"Grafana Dashboard: {url}")
    if open_browser:
        webbrowser.open(url)


@cli.command(help="Generate an application reliability, SLO, and smoke-test report.")
@click.option("--app", "app_name", default=None, help="Limit report checks to one app.")
@click.pass_context
def report(ctx: click.Context, app_name: str | None) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    root = _root_from_config(cfg_path)
    targets = _select_apps(cfg, app_name)
    smoke_results = [run_smoke_test(a) for a in targets]
    test_paths = write_test_reports(smoke_results, root, name_prefix="appops-report")
    sre_md = generate_reliability_report(cfg, root)
    click.echo(f"SRE Markdown Report: {sre_md}")
    click.echo(f"Smoke JSON/HTML:     {test_paths['json']} | {test_paths['html']}")


@cli.command(help="Remove an application from appops.yaml without deleting its source or data.")
@click.option("--name", required=True, help="Application name to unregister.")
@click.pass_context
def remove(ctx: click.Context, name: str) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    before = len(cfg.get("applications", []))
    cfg["applications"] = [a for a in cfg.get("applications", []) if a["name"] != name]
    if len(cfg["applications"]) == before:
        raise click.ClickException(f"Application {name!r} was not found in {cfg_path}.")
    save_config(cfg, cfg_path)
    if (_root_from_config(cfg_path) / ".appops").exists():
        generate_runtime_artifacts(cfg, _root_from_config(cfg_path))
    click.echo(f"Removed {name!r} from {cfg_path}. Target source code and data were not modified.")


@cli.command(help="Run the local AppOps Control UI on 127.0.0.1.")
@click.option("--port", default=None, type=int, help="Local port (defaults to ports.control_ui in appops.yaml).")
@click.pass_context
def ui(ctx: click.Context, port: int | None) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    cfg = _load_or_fail(cfg_path)
    bind_port = port or int(cfg.get("ports", {}).get("control_ui", 8085))
    flask_app = create_ui_app(cfg_path, _root_from_config(cfg_path))
    click.echo(f"Starting AppOps Control UI at http://127.0.0.1:{bind_port}")
    flask_app.run(host="127.0.0.1", port=bind_port, debug=False, use_reloader=False)


@cli.command("security-scan", help="Run local OSS security scanners against a chosen project directory.")
@click.option("--dir", "target_dir", required=True, type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--image", "image_ref", default=None, help="Optional local container image for Syft SBOM + Trivy scan.")
@click.pass_context
def security_scan(ctx: click.Context, target_dir: Path, image_ref: str | None) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    summary = run_security_scans(target_dir, _root_from_config(cfg_path), image_ref=image_ref)
    for item in summary["results"]:
        click.echo(f"- {item['tool']:12s} ({item['scope']:25s}): {item['status']} findings={item.get('findings')}")
    click.echo(f"Note: {summary['coverage_note']}")
    click.echo(f"Summary saved: {summary['summary_file']}")


@cli.command(help="Print copyable integration snippets for Docker Compose or OTel runtimes.")
@click.option("--target", required=True, type=click.Choice(["docker-compose", "python", "nodejs", "java", "dotnet", "go", "php"]))
@click.option("--app", "app_name", default="my-app", show_default=True)
@click.option("--service", "service_name", default="web", show_default=True)
@click.pass_context
def integrate(ctx: click.Context, target: str, app_name: str, service_name: str) -> None:
    cfg_path: Path = ctx.obj["config_path"]
    otel_port = 4318
    if cfg_path.exists():
        cfg = load_and_validate_config(cfg_path, resolve_dns=False)
        otel_port = int(cfg.get("ports", {}).get("otel_http", 4318))
    click.echo(render_integration_guide(target, app_name=app_name, service_name=service_name, otel_port=otel_port))


if __name__ == "__main__":
    cli()
