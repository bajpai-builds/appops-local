# Security Review

## 1. Security Controls Implemented

| Layer | Control | Implementation & Verification |
| :--- | :--- | :--- |
| **Network** | Localhost-only host port bindings | `compose.yaml` binds `127.0.0.1:8000`, `127.0.0.1:3000`, `127.0.0.1:9090`, `127.0.0.1:9093`; `synthetic` (`9101`) is internal only (`Ports={"9101/tcp":null}`). Verified with `netstat -ano` and `docker inspect`. |
| **Network** | Isolated container bridge | Dedicated `observability-net` bridge network; no `network_mode: host`, no Docker socket mount. |
| **API Auth** | Token-protected simulation endpoints | `POST /simulate/fail` and `POST /simulate/slow` require `X-Sim-Token` verified with `hmac.compare_digest()`. Missing/wrong token returns `401`; missing/short (`<24` chars)/placeholder `SIMULATE_TOKEN` fails closed (`503`). |
| **Input & Error Handling** | Strict validation & safe JSON errors | `enabled` allows only `'0'`/`'1'`; `seconds` validates finite floats in `0..5`; `DEMO_DELAY` parses safely; `404`/`405`/`500` return clean JSON without tracebacks or secrets; `debug=False`. |
| **Probe Hardening** | URL scheme validation & resilient loop | `synthetic/probe.py` allows only `http://` and `https://` URLs with valid hosts (`file://` rejected) and catches unexpected exceptions so monitoring never stops silently. |
| **Container Runtime** | Non-root execution | `app` & `synthetic` run as `USER 65534`; `prometheus` & `alertmanager` run as `nobody` (`65534`); `grafana` runs as `472`; `k8s/app.yaml` enforces `runAsNonRoot: true`, `runAsUser: 65534`, `seccompProfile: RuntimeDefault`. |
| **Container Runtime** | Capabilities & privilege escalation | `cap_drop: [ALL]` and `security_opt: [no-new-privileges:true]` verified across all 5 Compose containers and `k8s/app.yaml`. |
| **Container Runtime** | Read-only filesystems | `ReadOnlyRootfs=true` verified on `app` (`/tmp` `tmpfs` `noexec,nosuid`), `synthetic`, `prometheus` (`/prometheus` `tmpfs`), `alertmanager` (`/alertmanager` `tmpfs`), and Kubernetes `incident-lab-app` (`/tmp` `emptyDir`). |
| **Secrets Hygiene** | Blank `.env.example`, random `.env`, fail-closed Compose | `.env.example` contains blank keys only; `.env` holds 64-char hex values; `compose.yaml` uses `${VAR:?...}`; `.gitignore` excludes `.env`, `.backups/`, `.venv/`, `tools/`, `credentials*`. |
| **Supply Chain** | Pinned packages & checksum-verified binaries | Direct + transitive pins (`==`) in `app/requirements.txt` (`Flask==3.1.3`, `gunicorn==26.0.0`, `prometheus-client==0.27.0`), `synthetic/requirements.txt`, `tests/requirements-dev.txt` (`PyYAML==6.0.5`); `kind.exe` and `velero.exe` verified against official SHA-256 digests. |

---

## 2. Verified Exceptions, Residual Risks & Limitations

1. **Grafana `ReadOnlyRootfs=false`:** Grafana stores its SQLite database (`grafana.db`) and runtime files under `/var/lib/grafana` and `/var/log/grafana`, while `/var/lib/grafana/dashboards` is mounted `:ro` inside `/var/lib/grafana`. Keeping Grafana's rootfs writable avoids overlay conflicts while still enforcing `cap_drop: [ALL]`, `no-new-privileges:true`, non-root `uid=472`, and CPU/memory caps.
2. **`.env` Threat Model (Docker Daemon Access):** `.env` prevents accidental Git commits and avoids baking secrets into image layers, **but** Docker Compose injects `SIMULATE_TOKEN` and `GF_SECURITY_ADMIN_PASSWORD` as container environment variables. Any user or process with Docker daemon access can inspect them via `docker inspect`. Production workloads should use a secret manager (Vault, KMS/Key Vault, or Kubernetes Secrets with RBAC and encryption at rest).
3. **Windows NTFS Permissions:** On Windows, `os.open(..., 0o600)` does **not** enforce private POSIX-style file permissions. `Get-Acl .env` confirmed inherited NTFS permissions granting `ReadAndExecute` to `CodexSandboxUsers` alongside `FullControl` for the owner, `SYSTEM`, and `Administrators`.
4. **No Local TLS (`127.0.0.1` HTTP):** Local HTTP traffic on `127.0.0.1` is unencrypted, which is acceptable only for a single-user local lab where traffic never leaves localhost.
5. **Ephemeral Local MinIO (`tools/00-minio-deployment.yaml`):** Uses `emptyDir` storage and upstream evaluation credentials strictly inside the disposable local `kind` cluster (`tools/` is git-ignored). It is an educational backup/restore exercise, not durable disaster recovery.
6. **Dependency Locking:** Packages are pinned with exact `==` versions rather than `pip --require-hashes`, because `MarkupSafe` and `PyYAML` ship platform-specific wheels (`win_amd64` vs. `manylinux`).
