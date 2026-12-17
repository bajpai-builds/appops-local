"""Static configuration, YAML/JSON, .gitignore, and security hygiene validator."""

import json
from pathlib import Path
import re
import sys
import yaml

ROOT = Path(__file__).resolve().parent.parent

YAML_FILES = [
    ROOT / "compose.yaml",
    ROOT / "monitoring/prometheus/prometheus.yml",
    ROOT / "monitoring/prometheus/alerts.yml",
    ROOT / "monitoring/alertmanager/alertmanager.yml",
    ROOT / "monitoring/grafana/provisioning/datasources/datasource.yml",
    ROOT / "monitoring/grafana/provisioning/dashboards/provider.yml",
]

K8S_YAML_FILES = [
    ROOT / "k8s/namespace.yaml",
    ROOT / "k8s/app.yaml",
    ROOT / "k8s/velero-demo-workload.yaml",
]

JSON_FILES = [
    ROOT / "monitoring/grafana/dashboards/incident-lab.json",
]

EXPECTED_SERVICES = {"app", "synthetic", "prometheus", "alertmanager", "grafana"}
SUSPICIOUS_PATTERNS = [
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
    re.compile(r"local-demo-only-change-me"),
]


def validate_yaml_files() -> dict:
    parsed = {}
    for path in YAML_FILES:
        with path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        if not isinstance(data, dict):
            raise AssertionError(f"{path} did not parse into a YAML mapping")
        parsed[path.relative_to(ROOT).as_posix()] = data
    return parsed


def validate_json_files() -> None:
    for path in JSON_FILES:
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if path.name == "incident-lab.json":
            panels = data.get("panels", [])
            if len(panels) != 4:
                raise AssertionError(f"Expected 4 Grafana panels, found {len(panels)}")


def validate_compose_security(compose_data: dict) -> None:
    services = compose_data.get("services", {})
    if set(services.keys()) != EXPECTED_SERVICES:
        raise AssertionError(
            f"Unexpected compose services: {set(services.keys())} != {EXPECTED_SERVICES}"
        )

    for name, svc in services.items():
        if svc.get("privileged") is True:
            raise AssertionError(f"Service {name} must not run privileged")
        if svc.get("network_mode") == "host":
            raise AssertionError(f"Service {name} must not use host networking")
        for vol in svc.get("volumes", []):
            if "docker.sock" in str(vol):
                raise AssertionError(f"Service {name} must not mount docker.sock")

        for port in svc.get("ports", []):
            port_str = str(port)
            if not port_str.startswith("127.0.0.1:"):
                raise AssertionError(
                    f"Service {name} port {port_str!r} must bind to 127.0.0.1"
                )

        if name == "synthetic" and svc.get("ports"):
            raise AssertionError("synthetic service must not publish host ports")

        if "ALL" not in svc.get("cap_drop", []):
            raise AssertionError(f"Service {name} missing cap_drop: [ALL]")
        if "no-new-privileges:true" not in svc.get("security_opt", []):
            raise AssertionError(
                f"Service {name} missing security_opt no-new-privileges:true"
            )
        if not svc.get("healthcheck"):
            raise AssertionError(f"Service {name} missing healthcheck")

    app_env = services["app"].get("environment", {})
    grafana_env = services["grafana"].get("environment", {})
    if "SIMULATE_TOKEN" not in app_env or ":?" not in str(app_env["SIMULATE_TOKEN"]):
        raise AssertionError("app SIMULATE_TOKEN must use fail-closed :? interpolation")
    if "GF_SECURITY_ADMIN_PASSWORD" not in grafana_env or ":?" not in str(
        grafana_env["GF_SECURITY_ADMIN_PASSWORD"]
    ):
        raise AssertionError(
            "grafana GF_SECURITY_ADMIN_PASSWORD must use fail-closed :? interpolation"
        )


def validate_gitignore_and_env_example() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    required_rules = {".env", ".env.*", "!.env.example", ".backups/", ".venv/", ".appops/", "tools/"}
    missing = required_rules - set(line.strip() for line in gitignore)
    if missing:
        raise AssertionError(f".gitignore missing required rules: {sorted(missing)}")

    env_example = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    found_keys = {}
    for line in env_example:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        if not sep:
            raise AssertionError(f"Malformed line in .env.example: {line!r}")
        found_keys[key] = value

    for req_key in ("GF_SECURITY_ADMIN_PASSWORD", "SIMULATE_TOKEN"):
        if req_key not in found_keys:
            raise AssertionError(f".env.example missing {req_key}")
        if found_keys[req_key] != "":
            raise AssertionError(f".env.example {req_key} must remain blank")


def scan_candidate_files_for_secrets() -> int:
    skip_dirs = {".git", ".backups", ".venv", ".venv-sec", ".appops", "__pycache__", "tools"}
    scanned = 0
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel_parts = set(path.relative_to(ROOT).parts)
        if rel_parts & skip_dirs:
            continue
        if path.name == ".env" or path.name.startswith(".env.") and path.name != ".env.example":
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".exe", ".zip"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        scanned += 1
        for pat in SUSPICIOUS_PATTERNS:
            # Allow app.py's WEAK_TOKENS blocklist, test_app.py's negative test, and this scanner definition.
            if path.name in {"app.py", "test_app.py", "validate_configs.py"} and pat.pattern == "local-demo-only-change-me":
                continue
            if pat.search(text):
                raise AssertionError(
                    f"Suspicious secret/placeholder pattern {pat.pattern!r} found in {path.relative_to(ROOT)}"
                )
    return scanned


def validate_k8s_yaml_files() -> int:
    doc_count = 0
    for path in K8S_YAML_FILES:
        with path.open("r", encoding="utf-8") as fh:
            docs = list(yaml.safe_load_all(fh))
        if not docs or any(not isinstance(d, dict) for d in docs):
            raise AssertionError(f"{path} did not parse into valid Kubernetes YAML documents")
        doc_count += len(docs)
    return doc_count


def main() -> int:
    parsed_yaml = validate_yaml_files()
    k8s_docs = validate_k8s_yaml_files()
    validate_json_files()
    validate_compose_security(parsed_yaml["compose.yaml"])
    validate_gitignore_and_env_example()
    scanned = scan_candidate_files_for_secrets()
    print(f"YAML validated (yaml.safe_load): {len(YAML_FILES)} files")
    print(f"Kubernetes YAML validated (yaml.safe_load_all): {len(K8S_YAML_FILES)} files ({k8s_docs} documents)")
    print(f"JSON validated (json.load): {len(JSON_FILES)} files")
    print("Compose security rules: PASS")
    print(".gitignore and .env.example rules: PASS")
    print(f"Static workspace secret scan (non-Git): {scanned} files scanned, 0 leaks")
    if not (ROOT / ".git").exists():
        print("Note: .git directory not initialized yet; Git-tracked file check deferred to Phase 8.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
