# Synthetic URL outage runbook (demo only)

**Trigger:** `SyntheticURLDown` after 20 seconds of failed synthetic probes.

1. **Validate:** Check `http://localhost:8000/health` and `synthetic_url_up` in Prometheus. Note local timestamp and HTTP status code.
   - Windows PowerShell: `Invoke-WebRequest -Uri http://localhost:8000/health -SkipHttpErrorCheck | Select-Object StatusCode, Content` (or `curl.exe -i http://localhost:8000/health`)
   - Bash: `curl -i http://localhost:8000/health`
2. **Assess scope:** Check `up{job="demo-app"}` and container status (`docker compose ps`).
   - If `up{job="demo-app"} == 1` and `app` container is `healthy`, the Flask/Gunicorn process and `/metrics` endpoint are alive even while `/health` fails.
   - If `up{job="demo-app"} == 0`, the process or scrape path itself may be down.
3. **Investigate:** Inspect only this lab's container logs (`docker compose logs --tail=50 app synthetic`). Confirm whether the deliberate demo failure flag was toggled before concluding root cause.
4. **Remediate:** If you deliberately enabled the demo failure, load `SIMULATE_TOKEN` silently from `.env` in memory (never print it) and disable the failure flag:
   - Windows PowerShell:
     ```powershell
     $tok = (Select-String -Path .env -Pattern '^SIMULATE_TOKEN=(.+)$').Matches.Groups[1].Value
     Invoke-RestMethod -Method Post -Uri "http://localhost:8000/simulate/fail?enabled=0" -Headers @{ "X-Sim-Token" = $tok }
     ```
   - Bash:
     ```bash
     set -a; source .env; set +a
     curl -i -X POST -H "X-Sim-Token: $SIMULATE_TOKEN" 'http://localhost:8000/simulate/fail?enabled=0'
     ```
   For unexpected failures, document findings rather than restarting containers blindly.
5. **Verify:** Confirm `/health` returns HTTP 200, `synthetic_url_up` returns to `1`, and `SyntheticURLDown` resolves in Prometheus and Alertmanager. Record recovery time.
6. **Escalation:** In a real organization, follow approved severity and escalation policies. This lab does not contact external teams.

**Safety:** No production URLs, tokens, customer names, or privileged commands. Never print `.env` secrets or copy lab commands into a production environment.
