# .NET / ASP.NET Core Integration

ASP.NET Core applications require adding the OpenTelemetry .NET SDK packages (`Program.cs`) or the OpenTelemetry .NET Automatic Instrumentation CLR profiler:

```powershell
dotnet add package OpenTelemetry.Extensions.Hosting
dotnet add package OpenTelemetry.Instrumentation.AspNetCore
dotnet add package OpenTelemetry.Exporter.OpenTelemetryProtocol
$env:OTEL_SERVICE_NAME = "my-dotnet-api"
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://127.0.0.1:4318"
dotnet run
```
