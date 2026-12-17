# Contributing & Extending AppOps Local

## Architecture Boundaries

1. Keep `appops/` generic — never hardcode usernames, local passwords, or demo-specific app names.
2. Preserve the core reference lab (`app/`, `synthetic/`, `compose.yaml`) and `advanced/` modules intact.
3. Add new language adapters in `appops/connectors/guides.py` and `integrations/<lang>/`.
4. All outbound HTTP checks in AppOps must route through `appops.security.ssrf.safe_http_request` or `validate_target_url`.

## Running Local Validation Before Submitting Changes

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests\validate_configs.py
.\tools\gitleaks.exe git . --redact
```
