"""Directory-scoped local security scanning wrappers (OSS tools only)."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _find_tool(root_dir: Path, names: list[str]) -> str | None:
    """Resolve an executable inside tools/, .venv-sec/, .venv/, or PATH."""
    candidates: list[Path] = []
    for name in names:
        candidates.append(root_dir / "tools" / name)
        candidates.append(root_dir / ".venv-sec" / "Scripts" / name)
        candidates.append(root_dir / ".venv" / "Scripts" / name)
    for c in candidates:
        if c.exists() and c.is_file():
            return str(c)
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def validate_scan_directory(target_dir: str | Path) -> Path:
    """Ensure scan target is an existing directory and not a filesystem root."""
    p = Path(target_dir).resolve()
    if not p.exists() or not p.is_dir():
        raise ValueError(f"Scan target is not an existing directory: {target_dir}")
    # Prevent accidentally scanning an entire drive root (e.g. C:\ or /)
    if p == p.parent:
        raise ValueError(f"Refusing to scan filesystem root {p}; select a specific project folder.")
    return p


def run_security_scans(
    target_dir: str | Path,
    root_dir: str | Path,
    *,
    image_ref: str | None = None,
) -> dict[str, Any]:
    """Run local OSS security tools against a single user-selected directory."""
    scan_path = validate_scan_directory(target_dir)
    root = Path(root_dir).resolve()
    out_dir = root / ".appops" / "security"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    results: list[dict[str, Any]] = []

    excluded_parts = {".venv", ".venv-sec", ".appops", ".backups", "tools", "node_modules", ".git"}

    # 1. Gitleaks (use git-aware scan when .git exists so ignored .env/.venv are skipped cleanly)
    gitleaks = _find_tool(root, ["gitleaks.exe", "gitleaks"])
    if gitleaks:
        gl_report = out_dir / f"gitleaks-{stamp}.json"
        if (scan_path / ".git").exists():
            gl_cmd = [gitleaks, "git", str(scan_path), "--redact", "--no-banner", "--report-format", "json", "--report-path", str(gl_report)]
        else:
            gl_cmd = [gitleaks, "dir", str(scan_path), "--redact", "--no-banner", "--report-format", "json", "--report-path", str(gl_report)]
        try:
            proc = subprocess.run(gl_cmd, capture_output=True, text=True, check=False, timeout=60)
            findings_count = 0
            if gl_report.exists():
                try:
                    findings_count = len(json.loads(gl_report.read_text(encoding="utf-8") or "[]"))
                except json.JSONDecodeError:
                    findings_count = -1
            gl_status = "passed" if proc.returncode == 0 and findings_count == 0 else ("findings" if findings_count > 0 else "error")
        except subprocess.TimeoutExpired:
            findings_count = None
            gl_status = "timeout"
        results.append(
            {
                "tool": "gitleaks",
                "scope": "secrets",
                "status": gl_status,
                "findings": findings_count,
                "report": str(gl_report) if gl_report.exists() else "",
            }
        )
    else:
        results.append({"tool": "gitleaks", "scope": "secrets", "status": "skipped_unavailable", "findings": None})

    # 2. Bandit (Python static analysis on explicit source .py files, excluding virtualenvs/backups)
    py_files = [
        p for p in scan_path.rglob("*.py")
        if not (set(p.relative_to(scan_path).parts) & excluded_parts)
    ]
    bandit = _find_tool(root, ["bandit.exe", "bandit"])
    if py_files and bandit:
        bd_report = out_dir / f"bandit-{stamp}.json"
        try:
            proc = subprocess.run(
                [bandit, "-f", "json", "-o", str(bd_report), *[str(p) for p in py_files]],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            issue_count = 0
            if bd_report.exists():
                try:
                    data = json.loads(bd_report.read_text(encoding="utf-8"))
                    issue_count = len(data.get("results", []))
                except json.JSONDecodeError:
                    issue_count = -1
            bd_status = "passed" if issue_count == 0 and proc.returncode in (0, 1) else ("findings" if issue_count > 0 else "error")
        except subprocess.TimeoutExpired:
            issue_count = None
            bd_status = "timeout"
        results.append(
            {
                "tool": "bandit",
                "scope": "python-sast",
                "files_checked": len(py_files),
                "status": bd_status,
                "findings": issue_count,
                "report": str(bd_report) if bd_report.exists() else "",
            }
        )
    elif not py_files:
        results.append({"tool": "bandit", "scope": "python-sast", "status": "not_applicable", "findings": None})
    else:
        results.append({"tool": "bandit", "scope": "python-sast", "status": "skipped_unavailable", "findings": None})

    # 3. Hadolint (Dockerfile lint)
    dockerfiles = [
        p for p in scan_path.rglob("Dockerfile*")
        if not (set(p.relative_to(scan_path).parts) & excluded_parts)
    ]
    hadolint = _find_tool(root, ["hadolint.exe", "hadolint"])
    if dockerfiles and hadolint:
        hl_findings = 0
        hl_errors = 0
        for df in dockerfiles:
            try:
                proc = subprocess.run([hadolint, "--format", "json", str(df)], capture_output=True, text=True, check=False, timeout=30)
                items = json.loads(proc.stdout or "[]")
                hl_findings += len(items)
            except (json.JSONDecodeError, subprocess.TimeoutExpired):
                hl_errors += 1
        results.append(
            {
                "tool": "hadolint",
                "scope": "dockerfile",
                "files_checked": len(dockerfiles),
                "status": "passed" if hl_findings == 0 and hl_errors == 0 else ("findings" if hl_findings > 0 else "error"),
                "findings": hl_findings,
            }
        )
    elif not dockerfiles:
        results.append({"tool": "hadolint", "scope": "dockerfile", "status": "not_applicable", "findings": None})
    else:
        results.append({"tool": "hadolint", "scope": "dockerfile", "status": "skipped_unavailable", "findings": None})

    # 4. pip-audit (Python requirements files)
    req_files = [
        p for p in scan_path.rglob("requirements*.txt")
        if not (set(p.relative_to(scan_path).parts) & excluded_parts)
    ]
    pip_audit = _find_tool(root, ["pip-audit.exe", "pip-audit"])
    if req_files and pip_audit:
        pa_findings = 0
        pa_err = False
        for rf in req_files:
            try:
                proc = subprocess.run(
                    [pip_audit, "-r", str(rf), "--no-deps", "--disable-pip", "--format", "json"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=30,
                )
                data = json.loads(proc.stdout or "{}")
                for dep in data.get("dependencies", []):
                    pa_findings += len(dep.get("vulns", []))
            except (json.JSONDecodeError, subprocess.TimeoutExpired):
                pa_err = True
        results.append(
            {
                "tool": "pip-audit",
                "scope": "python-dependencies",
                "files_checked": len(req_files),
                "status": "passed" if pa_findings == 0 and not pa_err else ("findings" if pa_findings > 0 else "error"),
                "findings": pa_findings,
            }
        )
    elif not req_files:
        results.append({"tool": "pip-audit", "scope": "python-dependencies", "status": "not_applicable", "findings": None})
    else:
        results.append({"tool": "pip-audit", "scope": "python-dependencies", "status": "skipped_unavailable", "findings": None})

    # 5. kube-linter (Kubernetes YAML)
    k8s_dirs = [p for p in (scan_path / "k8s", scan_path / "manifests") if p.exists() and p.is_dir()]
    kube_linter = _find_tool(root, ["kube-linter.exe", "kube-linter"])
    if k8s_dirs and kube_linter:
        kl_findings = 0
        kl_err = False
        for kd in k8s_dirs:
            proc = subprocess.run([kube_linter, "lint", str(kd), "--format", "json"], capture_output=True, text=True, check=False)
            try:
                data = json.loads(proc.stdout or "{}")
                kl_findings += len(data.get("Reports", []) or [])
            except json.JSONDecodeError:
                if proc.returncode != 0:
                    kl_err = True
        results.append(
            {
                "tool": "kube-linter",
                "scope": "kubernetes-manifests",
                "status": "passed" if kl_findings == 0 and not kl_err else ("findings" if kl_findings > 0 else "error"),
                "findings": kl_findings,
            }
        )
    elif not k8s_dirs:
        results.append({"tool": "kube-linter", "scope": "kubernetes-manifests", "status": "not_applicable", "findings": None})
    else:
        results.append({"tool": "kube-linter", "scope": "kubernetes-manifests", "status": "skipped_unavailable", "findings": None})

    # 6. Syft + Trivy (optional container image SBOM & CVE scan when image_ref specified)
    if image_ref:
        syft = _find_tool(root, ["syft.exe", "syft"])
        if syft:
            sbom_path = out_dir / f"sbom-{stamp}.spdx.json"
            proc = subprocess.run([syft, image_ref, "-o", f"spdx-json={sbom_path}"], capture_output=True, text=True, check=False)
            results.append(
                {
                    "tool": "syft",
                    "scope": "sbom",
                    "status": "passed" if proc.returncode == 0 and sbom_path.exists() else "error",
                    "report": str(sbom_path) if sbom_path.exists() else "",
                }
            )
        else:
            results.append({"tool": "syft", "scope": "sbom", "status": "skipped_unavailable"})

        trivy = _find_tool(root, ["trivy.exe", "trivy"])
        if trivy:
            trivy_path = out_dir / f"trivy-{stamp}.json"
            proc = subprocess.run(
                [trivy, "image", "--format", "json", "--output", str(trivy_path), image_ref],
                capture_output=True,
                text=True,
                check=False,
            )
            vuln_count = 0
            if trivy_path.exists():
                try:
                    data = json.loads(trivy_path.read_text(encoding="utf-8"))
                    for res in data.get("Results", []):
                        vuln_count += len(res.get("Vulnerabilities", []) or [])
                except json.JSONDecodeError:
                    vuln_count = -1
            results.append(
                {
                    "tool": "trivy",
                    "scope": "container-vulnerabilities",
                    "status": "passed" if proc.returncode == 0 and vuln_count == 0 else ("findings" if vuln_count > 0 else "error"),
                    "findings": vuln_count,
                    "report": str(trivy_path) if trivy_path.exists() else "",
                }
            )
        else:
            results.append({"tool": "trivy", "scope": "container-vulnerabilities", "status": "skipped_unavailable"})

    summary = {
        "scanned_directory": str(scan_path),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "image_ref": image_ref,
        "coverage_note": (
            "Static scanners only inspect known patterns and dependencies within the selected directory. "
            "Zero findings or skipped tools do NOT prove an application is free of vulnerabilities."
        ),
        "results": results,
    }
    summary_path = out_dir / f"security-summary-{stamp}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    summary["summary_file"] = str(summary_path)
    return summary
