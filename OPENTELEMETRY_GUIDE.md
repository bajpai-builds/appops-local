# OpenTelemetry Integration Guide

Enable AppOps tracing (`127.0.0.1:4318` OTLP HTTP -> OpenTelemetry Collector -> Grafana Tempo):

```powershell
.\appops.ps1 up --profile tracing
```

## Supported Runtimes & Explicit Requirements

| Language | Approach | Command / Requirement |
| --- | --- | --- |
| **Python** | Zero-code CLI (`opentelemetry-instrument`) or SDK | See `integrations/python/` & `advanced/app/app.py`. |
| **Node.js** | `--require` preload or `instrumentation.ts` (Next.js) | See `integrations/nodejs/`. |
| **Java** | `-javaagent:opentelemetry-javaagent.jar` | Zero-code Spring/Tomcat agent; see `integrations/java/`. |
| **.NET** | SDK middleware (`AddOpenTelemetry()`) or CLR profiler | Requires `Program.cs` SDK registration or profiler; see `integrations/dotnet/`. |
| **Go / PHP** | SDK middleware / PECL extension | Extensible adapters; see `integrations/go/`. |

Zero-code agents cover HTTP servers and popular drivers automatically; add manual spans when custom business steps or secret scrubbing are required.
