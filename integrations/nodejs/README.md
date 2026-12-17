# Node.js / Express / Next.js Integration

## Option 1: Preload instrumentation (no app logic changes)

```powershell
npm install @opentelemetry/sdk-node @opentelemetry/auto-instrumentations-node @opentelemetry/exporter-trace-otlp-http
$env:OTEL_SERVICE_NAME="my-node-app"
$env:OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318"
node --require ./instrumentation.js server.js
```

Note: Next.js App Router applications should register `NodeSDK` inside `instrumentation.ts` / `register()` instead of `--require` if bundled with webpack/turbopack.
