# Go Integration (Extensible SDK Adapter)

Go does not support reflection-based zero-code byte-code injection in standard builds. Add `otelhttp.NewHandler` around your router/handler:

```powershell
$env:OTEL_SERVICE_NAME = "my-go-service"
$env:OTEL_EXPORTER_OTLP_ENDPOINT = "http://127.0.0.1:4318"
```

Expose `/metrics` using `github.com/prometheus/client_golang/prometheus/promhttp` and register with `appops add --metrics-path /metrics`.
