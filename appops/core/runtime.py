"""Runtime operations: doctor diagnostics, Compose up/down, status, and log queries."""

import http.client
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import socket
import subprocess
from typing import Any
import urllib.parse

from appops.core.generator import RUNTIME_DIR_NAME, generate_runtime_artifacts

COMPOSE_PROJECT = "appops-local"


def ensure_local_env(root_dir: Path) -> Path:
    """Create .env with random 256-bit hex credentials if missing, never overwriting or printing."""
    env_path = root_dir / ".env"
    if env_path.exists():
        return env_path
    pw = secrets.token_hex(32)
    tok = secrets.token_hex(32)
    fd = os.open(str(env_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"GF_SECURITY_ADMIN_PASSWORD={pw}\nSIMULATE_TOKEN={tok}\n")
    return env_path


def _is_port_listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def run_doctor(config: dict[str, Any] | None, root_dir: Path) -> dict[str, Any]:
    """Check OS, CPU, disk, Python, Docker, Git, and required local ports."""
    disk_free_gb = round(shutil.disk_usage(root_dir).free / (1024**3), 2)
    cpu_count = os.cpu_count() or 1
    docker_ok = False
    docker_ver = "not installed"
    compose_ver = "not installed"
    daemon_ok = False

    if shutil.which("docker"):
        try:
            docker_ver = subprocess.check_output(
                ["docker", "--version"], text=True, stderr=subprocess.STDOUT, timeout=5
            ).strip()
            docker_ok = True
        except Exception:
            pass
        try:
            compose_ver = subprocess.check_output(
                ["docker", "compose", "version"], text=True, stderr=subprocess.STDOUT, timeout=5
            ).strip()
        except Exception:
            pass
        try:
            subprocess.check_call(
                ["docker", "info"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
            daemon_ok = True
        except Exception:
            daemon_ok = False

    git_ver = "not installed"
    if shutil.which("git"):
        try:
            git_ver = subprocess.check_output(
                ["git", "--version"], text=True, stderr=subprocess.STDOUT, timeout=5
            ).strip()
        except Exception:
            pass

    ports_to_check = (config or {}).get("ports") or {
        "control_ui": 8085,
        "prometheus": 9090,
        "alertmanager": 9093,
        "grafana": 3000,
        "blackbox": 9115,
    }
    busy_ports = {
        name: port
        for name, port in ports_to_check.items()
        if _is_port_listening(int(port))
    }

    return {
        "os": f"{platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "cpu_cores": cpu_count,
        "disk_free_gb": disk_free_gb,
        "docker_cli": docker_ok,
        "docker_version": docker_ver,
        "compose_version": compose_ver,
        "docker_daemon_running": daemon_ok,
        "git_version": git_ver,
        "busy_ports": busy_ports,
        "ready_for_basic": docker_ok and daemon_ok and disk_free_gb >= 2.0,
    }


def _active_profiles(config: dict[str, Any], extra_profiles: tuple[str, ...] = ()) -> list[str]:
    profiles = ["basic"]
    mods = config.get("modules") or {}
    if mods.get("metrics"):
        profiles.append("metrics")
    if mods.get("logs"):
        profiles.append("logs")
    if mods.get("tracing"):
        profiles.append("tracing")
    for p in extra_profiles:
        if p not in profiles:
            profiles.append(p)
    return profiles


def _compose_base_cmd(root_dir: Path, profiles: list[str]) -> list[str]:
    rt = root_dir / RUNTIME_DIR_NAME
    cmd = [
        "docker",
        "compose",
        "-p",
        COMPOSE_PROJECT,
        "-f",
        str(rt / "compose.yaml"),
        "--env-file",
        str(root_dir / ".env"),
    ]
    for p in profiles:
        cmd.extend(["--profile", p])
    return cmd


def appops_up(
    config: dict[str, Any],
    root_dir: Path,
    extra_profiles: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Generate .appops/ configs, validate quietly, and start selected AppOps profiles."""
    ensure_local_env(root_dir)
    rt = generate_runtime_artifacts(config, root_dir)
    profiles = _active_profiles(config, extra_profiles)

    # Check if AppOps containers are already running vs port occupied by another stack
    existing_ps = subprocess.check_output(
        ["docker", "ps", "--filter", f"label=com.docker.compose.project={COMPOSE_PROJECT}", "-q"],
        text=True,
    ).strip()

    if not existing_ps:
        needed_ports = ["blackbox", "prometheus", "alertmanager", "grafana"]
        if "logs" in profiles:
            needed_ports.extend(["loki", "alloy"])
        if "tracing" in profiles:
            needed_ports.extend(["tempo", "otel_http"])
        conflicts = {
            name: config["ports"][name]
            for name in needed_ports
            if _is_port_listening(config["ports"][name])
        }
        if conflicts:
            raise RuntimeError(
                f"Port conflict detected on {conflicts}. Stop the conflicting service or update 'ports:' in appops.yaml."
            )

    base_cmd = _compose_base_cmd(root_dir, profiles)
    subprocess.check_call(base_cmd + ["config", "--quiet"])
    subprocess.check_call(base_cmd + ["up", "-d"])
    return {"runtime_dir": str(rt), "profiles": profiles}


def appops_down(
    config: dict[str, Any], root_dir: Path, *, purge: bool = False
) -> None:
    """Stop only AppOps-managed Compose services without affecting user applications."""
    rt = root_dir / RUNTIME_DIR_NAME
    if not (rt / "compose.yaml").exists():
        return
    profiles = ["basic", "metrics", "logs", "tracing", "testing"]
    cmd = _compose_base_cmd(root_dir, profiles) + ["down"]
    if purge:
        cmd.append("--volumes")
    subprocess.check_call(cmd)


def _http_json(url: str, timeout: float = 3.0) -> Any:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError(f"Refusing non-local HTTP query: {url}")
    path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    conn = http.client.HTTPConnection("127.0.0.1", int(parsed.port or 80), timeout=timeout)
    try:
        conn.request("GET", path)
        r = conn.getresponse()
        if r.status >= 400:
            raise RuntimeError(f"HTTP {r.status} from local observability endpoint")
        return json.loads(r.read().decode("utf-8"))
    finally:
        conn.close()


def get_status(config: dict[str, Any], root_dir: Path) -> dict[str, Any]:
    """Collect live AppOps container, Prometheus target, probe, and alert status."""
    ports = config["ports"]
    containers = []
    try:
        raw = subprocess.check_output(
            [
                "docker",
                "ps",
                "--filter",
                f"label=com.docker.compose.project={COMPOSE_PROJECT}",
                "--format",
                "{{.Names}}|{{.Status}}|{{.Ports}}",
            ],
            text=True,
            timeout=5,
        )
        for line in raw.splitlines():
            if "|" in line:
                name, st, pts = line.split("|", 2)
                containers.append({"name": name, "status": st, "ports": pts})
    except Exception:
        pass

    probes: dict[str, dict[str, Any]] = {}
    alerts: list[dict[str, Any]] = []
    prom_url = f"http://127.0.0.1:{ports['prometheus']}"
    am_url = f"http://127.0.0.1:{ports['alertmanager']}"

    try:
        res_up = _http_json(
            prom_url + "/api/v1/query?query=" + urllib.parse.quote('probe_success{job=~"blackbox-.*"}')
        )["data"]["result"]
        for item in res_up:
            app_name = item["metric"].get("app", item["metric"].get("job"))
            probes.setdefault(app_name, {})["up"] = item["value"][1] == "1"

        res_dur = _http_json(
            prom_url + "/api/v1/query?query=" + urllib.parse.quote('probe_duration_seconds{job=~"blackbox-.*"}')
        )["data"]["result"]
        for item in res_dur:
            app_name = item["metric"].get("app", item["metric"].get("job"))
            probes.setdefault(app_name, {})["latency_ms"] = round(float(item["value"][1]) * 1000.0, 2)

        res_code = _http_json(
            prom_url + "/api/v1/query?query=" + urllib.parse.quote('probe_http_status_code{job=~"blackbox-.*"}')
        )["data"]["result"]
        for item in res_code:
            app_name = item["metric"].get("app", item["metric"].get("job"))
            probes.setdefault(app_name, {})["http_status"] = int(float(item["value"][1]))
    except Exception:
        pass

    try:
        am_data = _http_json(am_url + "/api/v2/alerts")
        for a in am_data:
            alerts.append(
                {
                    "alertname": a.get("labels", {}).get("alertname"),
                    "app": a.get("labels", {}).get("app"),
                    "severity": a.get("labels", {}).get("severity"),
                    "state": a.get("status", {}).get("state"),
                    "startsAt": a.get("startsAt"),
                }
            )
    except Exception:
        pass

    return {
        "containers": containers,
        "probes": probes,
        "active_alerts": alerts,
    }


def query_logs(
    config: dict[str, Any],
    *,
    service: str | None = None,
    level: str | None = None,
    trace_id: str | None = None,
    limit: int = 50,
) -> list[str]:
    """Query Loki via LogQL if available, returning formatted log lines."""
    ports = config["ports"]
    filters = ['job="appops-local"']
    if service:
        filters.append(f'service="{service}"')
    if level:
        filters.append(f'level="{level.upper()}"')
    expr = "{" + ", ".join(filters) + "} | json"
    if trace_id:
        expr += f' | trace_id="{trace_id}"'

    import time

    now_ns = time.time_ns()
    start_ns = now_ns - 3600 * 1_000_000_000
    url = (
        f"http://127.0.0.1:{ports['loki']}/loki/api/v1/query_range?"
        + urllib.parse.urlencode(
            {"query": expr, "start": start_ns, "end": now_ns, "limit": limit}
        )
    )
    data = _http_json(url, timeout=5)["data"]["result"]
    out = []
    for stream in data:
        for _ts, line in stream.get("values", []):
            out.append(line)
    return out
