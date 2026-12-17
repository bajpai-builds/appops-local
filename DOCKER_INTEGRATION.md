# Docker Integration Guide

## Why `localhost` Inside Containers Is Different

Inside any Docker container, `127.0.0.1` / `localhost` refers **only** to that container's own network namespace. AppOps Local handles this automatically:

- Host-bound apps (`http://127.0.0.1:8000`): `.appops/` rewrites probe/scrape targets inside containers to `http://host.docker.internal:8000` (with `extra_hosts: host.docker.internal:host-gateway`).
- Container-to-container Compose apps (`--mode docker`): Connect over the shared bridge network `appops-local_appops-net` using Docker DNS service names.

## Non-Invasive Compose Override (No Original File Edits)

Generate a snippet without modifying your existing `compose.yaml`:

```powershell
.\appops.ps1 integrate --target docker-compose --app my-app --service web
```

Attach without `docker.sock`:

```powershell
docker compose -f compose.yaml -f docker-compose.appops.override.yml up -d
```

## Clean Detachment Without Data Loss

```powershell
docker compose -f compose.yaml up -d
.\appops.ps1 remove --name my-app
```
