# Troubleshooting Guide (Windows 11, Docker Desktop & Networking)

## 1. Python Command Resolves to MSYS2

- Symptom: `python --version` works, but `pip` or Windows CA certificates fail.
- Fix: Always use `py -3.12` or `.\appops.ps1` (which explicitly invokes `.venv\Scripts\python.exe`).

## 2. Port Conflict on `127.0.0.1` (`3000`, `9090`, `9093`, `9115`, `8085`)

- Check conflicting processes without killing unrelated tools:
  ```powershell
  .\appops.ps1 doctor
  Get-NetTCPConnection -State Listen -LocalPort 3000,9090,9093,9115 -ErrorAction SilentlyContinue
  ```
- Fix: Stop the previous stack (`docker compose down` in the other folder) or customize `ports:` in `appops.yaml`.

## 3. Blackbox Probe Fails on `python -m http.server` with "Invalid HTTP version number"

- Cause: Python's `http.server` returns `HTTP/1.0`. AppOps Local's generated `blackbox.yml` includes `HTTP/1.0`, `HTTP/1.1`, and `HTTP/2.0`. Regenerate via `.\appops.ps1 up` if modifying `appops.yaml`.

## 4. Container Cannot Reach Windows Host App (`host.docker.internal`)

- Confirm the host app isn't blocked by Windows Defender Firewall on the WSL/vEthernet adapter, and check Blackbox directly:
  ```powershell
  Invoke-RestMethod "http://127.0.0.1:9115/probe?target=http://host.docker.internal:8092/index.html&module=http_static-site&debug=true"
  ```

## 5. Slow `localhost` Responses on Windows

- Windows resolves `localhost` to IPv6 `::1` first while Docker Desktop often binds IPv4 `127.0.0.1`, causing a ~2s fallback delay. Prefer `http://127.0.0.1:<port>`.
