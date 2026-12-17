# Architecture — AppOps Local

## High-Level Component Architecture

```text
+-------------------------------------------------------------------+
| Developer Machine (127.0.0.1 only)                                |
|                                                                   |
|  [appops CLI / Control UI :8085]  <--->  [appops.yaml + .env]     |
|           |                                                       |
|           v generates .appops/                                    |
|  +-------------------------------------------------------------+  |
|  | Docker Bridge Network: appops-local_appops-net              |  |
|  |                                                             |  |
|  |  Profile basic (default):                                   |  |
|  |    Blackbox Exporter (:9115) --> probes targets (HTTP/TLS)  |  |
|  |    Prometheus        (:9090) --> scrapes Blackbox + /metrics|  |
|  |    Alertmanager      (:9093) --> receives firing alerts     |  |
|  |    Grafana           (:3000) --> $app-templated overview    |  |
|  |                                                             |  |
|  |  Profile logs (optional):                                   |  |
|  |    Loki (:3100) <--- Grafana Alloy (:12345, explicit logs)  |  |
|  |                                                             |  |
|  |  Profile tracing (optional):                                |  |
|  |    Tempo (:3200) <-- OTel Collector (:4318 OTLP HTTP)       |  |
|  |                                                             |  |
|  |  Profile testing (on-demand):                               |  |
|  |    grafana/k6:2.4.0  (bounded VU/duration load profiles)    |  |
|  +-------------------------------------------------------------+  |
+-------------------------------------------------------------------+
```

## Preserved Reference Modules

- `app/`, `synthetic/`, `compose.yaml`, `monitoring/`, `k8s/`: Preserved original Phase 0–8 Cloud Incident Response Lab (reference Flask integration).
- `advanced/`: Preserved Phase 9–10/Advanced SRE modules (Alloy/Loki/Tempo/OTel/Helm/Kustomize/Calico/Velero/Flux/CI).
- `appops/`: Reusable product package (`cli`, `config`, `core`, `connectors`, `security`, `sre`, `testing`, `ui`) writing runtime artifacts inside git-ignored `.appops/`.

## Engineering Trade-Offs

- **Docker Compose Project Isolation:** AppOps uses `-p appops-local`, completely separate from `cloud-incident-lab` so stopping AppOps never stops the original demo app or connected user apps.
- **No `docker.sock` Mount:** Logs are collected via explicit read-only file mounts or OTLP rather than mounting `/var/run/docker.sock`, avoiding container-escape privilege escalation.
- **HTTP/1.0, 1.1, and 2.0 Probe Support:** Blackbox Exporter permits `HTTP/1.0` alongside `HTTP/1.1` and `HTTP/2.0` so lightweight dev servers (`python -m http.server`) probe accurately.
