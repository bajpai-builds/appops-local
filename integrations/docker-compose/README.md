# Docker Compose Integration

Connect an existing Docker Compose application without modifying its original `compose.yaml` or mounting `/var/run/docker.sock`.

## Attach

```powershell
# 1. Start AppOps so appops-local_appops-net exists
.\appops.ps1 up --profile tracing

# 2. Copy docker-compose.appops.override.yml beside your app's compose.yaml
# 3. Run your app with the override layered on top
docker compose -f compose.yaml -f docker-compose.appops.override.yml up -d
```

## Detach cleanly

```powershell
docker compose -f compose.yaml up -d
.\appops.ps1 remove --name my-compose-app
```

Note: Inside a container, `localhost` refers only to that container itself. Use `http://host.docker.internal:<port>` to reach host-bound apps, or use Docker DNS service names (e.g. `http://appops-otel-collector:4318`) across `appops-local_appops-net`.
