# Resource Guide & Planning Profiles

AppOps Local enables modules incrementally via Docker Compose profiles so developers can run `basic` URL monitoring even on modest laptops.

| Planning Profile | Active Compose Profiles | Approximate Container Mem Caps | Target Hardware Guidance |
| --- | --- | --- | --- |
| **`basic-8gb` (Default)** | `basic` (Blackbox, Prometheus, Alertmanager, Grafana) | ~700 MB total caps (`96m + 96m + 256m + 256m`) | 8 GB host RAM laptops |
| **`recommended-16gb`** | `basic`, `metrics`, `logs`, `tracing` (+ Loki, Alloy, Tempo, OTel Collector) | ~1.6 GB total caps | 16 GB host RAM machines |
| **`advanced-32gb`** | Above + on-demand `testing` (`k6`), `kind` Kubernetes, Velero/MinIO | Do not run `kind` + Velero + full Compose simultaneously below 16 GB free RAM | 32 GB+ workstations |

Note: These profiles are capacity planning guides, not rigid guarantees; run `.\appops.ps1 doctor` before launching stacks, and use `.\appops.ps1 down` when switching between heavy Kubernetes and Compose labs.
