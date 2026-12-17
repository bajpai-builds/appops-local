# Python Integration (Flask / FastAPI / Django)

## Option 1: Zero-code CLI instrumentation

```bash
pip install opentelemetry-distro opentelemetry-exporter-otlp
opentelemetry-bootstrap -a install
OTEL_SERVICE_NAME=my-python-app \
OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
opentelemetry-instrument python app.py
```

## Option 2: SDK integration

Copy `otel_snippet.py` or see the complete working Flask integration in `advanced/app/app.py`.
Zero-code instrumentation does not inject custom business spans or redact custom fields automatically; use the SDK for custom spans and structured JSON logging.
