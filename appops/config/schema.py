"""Declarative appops.yaml configuration model, loader, and strict validator."""

from pathlib import Path
import re
from typing import Any
import yaml

from appops.security.ssrf import SSRFError, validate_target_url

APP_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
ENV_VAR_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")
SUPPORTED_TYPES = frozenset(
    {
        "react",
        "nextjs",
        "nodejs",
        "flask",
        "django",
        "fastapi",
        "spring-boot",
        "dotnet",
        "go",
        "docker-compose",
        "kubernetes",
        "website",
    }
)
SUPPORTED_MODES = frozenset({"url", "docker", "instrumented"})
SUPPORTED_SCOPES = frozenset({"local", "public"})
SUPPORTED_PROFILES = frozenset({"basic-8gb", "recommended-16gb", "advanced-32gb"})
DEFAULT_PORTS = {
    "control_ui": 8085,
    "prometheus": 9090,
    "alertmanager": 9093,
    "grafana": 3000,
    "blackbox": 9115,
    "loki": 3100,
    "tempo": 3200,
    "otel_http": 4318,
    "alloy": 12345,
}
FORBIDDEN_PLAIN_SECRET_KEYS = frozenset(
    {"password", "token", "secret", "api_key", "apikey", "gf_security_admin_password"}
)


class ConfigError(ValueError):
    """Raised when appops.yaml fails schema or security validation."""


def _check_no_plaintext_secrets(obj: Any, path: str = "") -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            key_lower = str(k).lower()
            if key_lower in FORBIDDEN_PLAIN_SECRET_KEYS and isinstance(v, str) and v.strip():
                raise ConfigError(
                    f"Plaintext secret key {path}.{k} is forbidden in appops.yaml; use env var names instead"
                )
            _check_no_plaintext_secrets(v, f"{path}.{k}" if path else str(k))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _check_no_plaintext_secrets(item, f"{path}[{idx}]")


def default_config(project: str = "appops-workspace") -> dict[str, Any]:
    """Return a clean baseline appops.yaml dictionary."""
    return {
        "project": project,
        "environment": "local",
        "hardware_profile": "basic-8gb",
        "modules": {
            "metrics": False,
            "logs": False,
            "tracing": False,
            "testing": False,
            "security": False,
        },
        "ports": dict(DEFAULT_PORTS),
        "applications": [],
    }


def validate_app_entry(
    app: dict[str, Any], *, resolve_dns: bool = True
) -> dict[str, Any]:
    """Validate and normalize a single application entry."""
    if not isinstance(app, dict):
        raise ConfigError("Each application entry must be a mapping")

    name = str(app.get("name", "")).strip()
    if not APP_NAME_RE.fullmatch(name):
        raise ConfigError(
            f"Invalid app name {name!r}; use 1-40 lowercase letters, digits, or hyphens"
        )

    app_type = str(app.get("type", "website")).strip().lower()
    if app_type not in SUPPORTED_TYPES:
        raise ConfigError(
            f"Unsupported app type {app_type!r}; choose from {sorted(SUPPORTED_TYPES)}"
        )

    mode = str(app.get("mode", "url")).strip().lower()
    if mode not in SUPPORTED_MODES:
        raise ConfigError(
            f"Unsupported connection mode {mode!r}; choose from {sorted(SUPPORTED_MODES)}"
        )

    scope = str(app.get("target_scope", "public" if mode == "url" else "local")).strip().lower()
    if scope not in SUPPORTED_SCOPES:
        raise ConfigError(f"Unsupported target_scope {scope!r}; must be 'local' or 'public'")

    if mode in ("docker", "instrumented") and scope != "local":
        raise ConfigError(f"Mode {mode!r} is only valid with target_scope='local'")

    base_url = str(app.get("base_url", "")).strip()
    if resolve_dns:
        try:
            validate_target_url(base_url, target_scope=scope, connection_mode=mode)
        except SSRFError as exc:
            raise ConfigError(f"Application {name!r} failed target security check: {exc}") from exc
    else:
        if not base_url.startswith(("http://", "https://")):
            raise ConfigError(f"Application {name!r} base_url must start with http:// or https://")

    health_path = str(app.get("health_path", "/" if mode == "url" else "/health")).strip()
    if not health_path.startswith("/"):
        raise ConfigError(f"Application {name!r} health_path must start with '/'")

    metrics_path = app.get("metrics_path")
    if metrics_path is not None:
        metrics_path = str(metrics_path).strip()
        if not metrics_path.startswith("/"):
            raise ConfigError(f"Application {name!r} metrics_path must start with '/'")

    expected_status = app.get("expected_status", [200])
    if not isinstance(expected_status, list) or not expected_status or not all(
        isinstance(c, int) and 100 <= c <= 599 for c in expected_status
    ):
        raise ConfigError(f"Application {name!r} expected_status must be a list of HTTP codes (100-599)")

    interval = int(app.get("interval_seconds", 15))
    if not (5 <= interval <= 3600):
        raise ConfigError(f"Application {name!r} interval_seconds must be 5..3600")

    timeout = int(app.get("timeout_seconds", 5))
    if not (1 <= timeout <= 30):
        raise ConfigError(f"Application {name!r} timeout_seconds must be 1..30")

    tls_days = int(app.get("tls_expiry_warning_days", 14))
    if not (1 <= tls_days <= 365):
        raise ConfigError(f"Application {name!r} tls_expiry_warning_days must be 1..365")

    auth_env = app.get("auth_env_var")
    if auth_env is not None:
        auth_env = str(auth_env).strip()
        if auth_env and not ENV_VAR_RE.fullmatch(auth_env):
            raise ConfigError(f"Application {name!r} auth_env_var must be an UPPER_SNAKE_CASE env var name")

    slo = app.get("slo") or {}
    avail = float(slo.get("availability_target", 0.99))
    if not (0.5 <= avail < 1.0):
        raise ConfigError(f"Application {name!r} slo.availability_target must be in [0.5, 1.0)")

    normalized = {
        "name": name,
        "type": app_type,
        "mode": mode,
        "target_scope": scope,
        "base_url": base_url.rstrip("/"),
        "health_path": health_path,
        "metrics_path": metrics_path,
        "expected_status": expected_status,
        "keyword": app.get("keyword"),
        "interval_seconds": interval,
        "timeout_seconds": timeout,
        "tls_expiry_warning_days": tls_days,
        "auth_env_var": auth_env,
        "auth_header_name": str(app.get("auth_header_name", "X-Sim-Token")),
        "public_load_test_authorized": bool(app.get("public_load_test_authorized", False)),
        "docker": app.get("docker") or {},
        "otel": app.get("otel") or {},
        "tests": app.get("tests") or [],
        "slo": {
            "availability_target": avail,
            "latency_p95_ms": int(slo.get("latency_p95_ms", 500)),
            "window_days": int(slo.get("window_days", 7)),
            "is_training_slo": bool(slo.get("is_training_slo", True)),
        },
    }
    return normalized


def load_and_validate_config(
    path: str | Path, *, resolve_dns: bool = True
) -> dict[str, Any]:
    """Load appops.yaml using yaml.safe_load() and validate the full configuration."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Configuration file not found: {p}")

    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ConfigError("appops.yaml must parse into a YAML mapping")

    _check_no_plaintext_secrets(raw)

    project = str(raw.get("project", "appops-workspace")).strip()
    if not APP_NAME_RE.fullmatch(project):
        raise ConfigError(f"Invalid project name {project!r}")

    hw = str(raw.get("hardware_profile", "basic-8gb")).strip()
    if hw not in SUPPORTED_PROFILES:
        raise ConfigError(f"Unsupported hardware_profile {hw!r}")

    modules_raw = raw.get("modules") or {}
    modules = {
        "metrics": bool(modules_raw.get("metrics", False)),
        "logs": bool(modules_raw.get("logs", False)),
        "tracing": bool(modules_raw.get("tracing", False)),
        "testing": bool(modules_raw.get("testing", False)),
        "security": bool(modules_raw.get("security", False)),
    }

    ports_raw = raw.get("ports") or {}
    ports = dict(DEFAULT_PORTS)
    for key, val in ports_raw.items():
        if key not in DEFAULT_PORTS:
            raise ConfigError(f"Unknown port key {key!r}")
        pnum = int(val)
        if not (1024 <= pnum <= 65535):
            raise ConfigError(f"Port {key} must be between 1024 and 65535")
        ports[key] = pnum

    apps_raw = raw.get("applications") or []
    if not isinstance(apps_raw, list):
        raise ConfigError("'applications' must be a list")

    seen_names: set[str] = set()
    apps: list[dict[str, Any]] = []
    for item in apps_raw:
        norm = validate_app_entry(item, resolve_dns=resolve_dns)
        if norm["name"] in seen_names:
            raise ConfigError(f"Duplicate application name: {norm['name']!r}")
        seen_names.add(norm["name"])
        apps.append(norm)

    return {
        "project": project,
        "environment": str(raw.get("environment", "local")).strip(),
        "hardware_profile": hw,
        "modules": modules,
        "ports": ports,
        "applications": apps,
    }


def save_config(config: dict[str, Any], path: str | Path) -> None:
    """Persist validated appops.yaml safely."""
    p = Path(path)
    p.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
