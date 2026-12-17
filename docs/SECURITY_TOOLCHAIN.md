# Security Toolchain & Scan Report Summary

All scanners ran locally under free OSS licences with zero secrets exposed in reports (saved in `advanced/security-reports/`).

| Tool | Version & Licence | Target | Actual Findings |
| :--- | :--- | :--- | :--- |
| **Gitleaks** | `v8.30.1` (`MIT`) | Git repo (`gitleaks git . --redact`) | **`0` leaks** (`103.02 KB` scanned) |
| **Bandit** | `1.9.4` (`Apache-2.0`) | `app`, `synthetic`, `advanced/app`, `advanced/synthetic` | **`9` Medium** (`B108` `/tmp/demo-fail` / `/tmp/demo-dep-fail` inside per-container isolated `tmpfs`; `B104` intentional internal `0.0.0.0:9101` bind in synthetic probe) |
| **pip-audit** | `2.10.1` (`Apache-2.0`) | `app/requirements.txt` & `advanced/app/requirements.txt` | **`0` vulnerabilities** |
| **Hadolint** | `v2.16.1` (`GPL-3.0`) | All 4 Dockerfiles | **`0` issues** (`exit=0`) |
| **Syft** | `v1.58.0` (`Apache-2.0`) | `advanced-app:latest` | CycloneDX SBOM generated (**`663` components**) |
| **Trivy** | `v0.77.0` (`Apache-2.0`) | `advanced-app:latest` | **Python packages: `0` CRITICAL, `0` HIGH.** Debian `13.8` base OS: `0` CRITICAL, `60` HIGH, `93` MEDIUM, `90` LOW, `21` UNKNOWN |
| **kube-linter** | `v0.8.3` (`Apache-2.0`) | `k8s/`, rendered Helm chart, Kustomize hardened overlay | **`0` findings** |

## Honest Security Engineering Takeaways

1. **`0` Python CVEs vs `60` Base-OS HIGH CVEs:** Separating `python-pkg` from `debian 13.8` OS packages in Trivy highlights why production teams rebuild base images regularly or adopt minimal distroless/Chainguard bases.
2. **Bandit `B108` & `B104`:** Automated scanners produce contextual findings that engineers must triage rather than blindly suppress—`/tmp` inside our `read_only: true` single-user container `tmpfs` is isolated from host/other containers, and `0.0.0.0:9101` is unexposed on the host.
