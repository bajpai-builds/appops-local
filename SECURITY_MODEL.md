# Security Model — AppOps Local

## 1. Threat Boundaries & Controls

| Threat Vector | Control Implemented (`appops/security/ssrf.py`, `schema.py`, `generator.py`) |
| --- | --- |
| **SSRF / Cloud Metadata Access** | Rejects non-HTTP(S) schemes (`file://`, `ftp://`, `gopher://`), always blocks cloud metadata/link-local CIDRs (`169.254.0.0/16`, `fe80::/10`, `fd00:ec2::254`), and resolves DNS before connecting. |
| **DNS Rebinding & Private LAN Probing** | Separates `target_scope: public` from `target_scope: local`. `public` rejects loopback, RFC1918 private networks, multicast, and CGNAT IPs. `safe_http_request` revalidates every redirect hop. |
| **Credential Leak Across Redirects** | Strips `Authorization`, `Cookie`, `X-Api-Key`, `X-Auth-Token`, and `X-Sim-Token` whenever a redirect changes hostname. |
| **Plaintext Secrets in Config / Reports** | `schema.py` forbids `password`, `token`, `secret`, `api_key` keys in `appops.yaml`; headers use `${ENV_VAR}` expansion; logs, test JSON/HTML reports, and UI outputs redact URL userinfo, query tokens, and sensitive headers. |
| **Network Exposure & Container Escape** | All published container ports bind strictly to `127.0.0.1`; `cap_drop: [ALL]`, `no-new-privileges:true`, read-only root filesystems where compatible, memory/CPU limits, and zero `docker.sock` mounts. |
| **Abusive Load Testing** | `k6` uses bounded VU/duration presets; `public` targets and the `stress` profile refuse execution without explicit `--acknowledge-authorization`. |

## 2. Known Local Limitations

- `.env` prevents secrets from entering Git history or Docker image layers, **but does not protect credentials from local users who already control the Docker daemon or Windows host account.**
- On Windows NTFS, POSIX `os.open(..., 0o600)` does **not** enforce strict single-user NTFS ACLs; inspect file ACLs with `Get-Acl .env` on shared workstations.
- Static scanners (`gitleaks`, `bandit`, `pip-audit`, `hadolint`, `trivy`, `syft`, `kube-linter`) only inspect explicitly selected local directories and known patterns — zero findings never guarantees the absence of vulnerabilities.
