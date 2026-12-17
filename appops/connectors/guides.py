"""Copyable integration snippets and non-invasive Docker Compose overrides."""

from __future__ import annotations

from typing import Any


def generate_docker_compose_override(service_name: str, app_name: str, otel_port: int = 4318) -> str:
    """Return a non-invasive docker-compose.appops.override.yml without altering the original Compose file."""
    return f"""# Save as docker-compose.appops.override.yml alongside your app's compose.yaml.
# Start with: docker compose -f compose.yaml -f docker-compose.appops.override.yml up -d
# Detach cleanly anytime: docker compose -f compose.yaml up -d
networks:
  appops-net:
    external: true
    name: appops-local_appops-net

services:
  {service_name}:
    networks:
      - default
      - appops-net
    environment:
      - OTEL_SERVICE_NAME={app_name}
      - OTEL_EXPORTER_OTLP_ENDPOINT=http://appops-otel-collector:{otel_port}
      - OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
      - OTEL_TRACES_EXPORTER=otlp
      - OTEL_METRICS_EXPORTER=none
      - OTEL_LOGS_EXPORTER=none
"""


LANGUAGE_GUIDES: dict[str, dict[str, Any]] = {
    "python": {
        "title": "Python (Flask / FastAPI / Django) — OpenTelemetry Integration",
        "zero_code": (
            "pip install opentelemetry-distro opentelemetry-exporter-otlp\n"
            "opentelemetry-bootstrap -a install\n"
            "export OTEL_SERVICE_NAME=my-python-app\n"
            "export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318\n"
            "export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf\n"
            "opentelemetry-instrument python app.py"
        ),
        "sdk_note": "Zero-code auto-instrumentation works best for Flask/FastAPI/Requests/SQLAlchemy; add manual spans for custom business logic.",
    },
    "nodejs": {
        "title": "Node.js (Express / Fastify / Next.js) — OpenTelemetry Integration",
        "zero_code": (
            "npm install --save @opentelemetry/api @opentelemetry/auto-instrumentations-node @opentelemetry/sdk-node\n"
            "set OTEL_SERVICE_NAME=my-node-app\n"
            "set OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318\n"
            "node --require @opentelemetry/auto-instrumentations-node/register server.js"
        ),
        "sdk_note": "For custom Next.js/SSR spans or structured trace_id log injection, initialize NodeSDK in instrumentation.js.",
    },
    "java": {
        "title": "Java (Spring Boot / Quarkus / Micronaut) — OpenTelemetry Java Agent",
        "zero_code": (
            "java -javaagent:opentelemetry-javaagent.jar \\\n"
            "  -Dotel.service.name=my-java-service \\\n"
            "  -Dotel.exporter.otlp.endpoint=http://127.0.0.1:4318 \\\n"
            "  -Dotel.exporter.otlp.protocol=http/protobuf \\\n"
            "  -jar target/app.jar"
        ),
        "sdk_note": "The official OpenTelemetry Java agent instruments Spring Web, JDBC, and HTTP clients without modifying application code.",
    },
    "dotnet": {
        "title": ".NET (ASP.NET Core) — OpenTelemetry SDK",
        "zero_code": (
            "dotnet add package OpenTelemetry.Extensions.Hosting\n"
            "dotnet add package OpenTelemetry.Instrumentation.AspNetCore\n"
            "dotnet add package OpenTelemetry.Exporter.OpenTelemetryProtocol\n"
            "$env:OTEL_SERVICE_NAME='my-dotnet-api'\n"
            "$env:OTEL_EXPORTER_OTLP_ENDPOINT='http://127.0.0.1:4318'\n"
            "dotnet run"
        ),
        "sdk_note": "ASP.NET Core requires registering builder.Services.AddOpenTelemetry() in Program.cs unless using the .NET CLR profiler auto-instrumentation.",
    },
    "go": {
        "title": "Go (net/http / Gin) — Extensible SDK Adapter",
        "zero_code": (
            "go get go.opentelemetry.io/otel go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp\n"
            "$env:OTEL_SERVICE_NAME='my-go-service'\n"
            "$env:OTEL_EXPORTER_OTLP_ENDPOINT='http://127.0.0.1:4318'"
        ),
        "sdk_note": "Go requires compile-time SDK middleware (e.g. otelhttp.NewHandler); zero-code binary injection is experimental via eBPF.",
    },
    "php": {
        "title": "PHP (Laravel / Symfony) — Extensible SDK Adapter",
        "zero_code": (
            "composer require open-telemetry/sdk open-telemetry/exporter-otlp\n"
            "OTEL_SERVICE_NAME=my-php-app OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 php -S 127.0.0.1:8080"
        ),
        "sdk_note": "PHP auto-instrumentation requires the PECL opentelemetry C extension plus framework composer packages.",
    },
}


def render_integration_guide(target: str, app_name: str = "my-app", service_name: str = "web", otel_port: int = 4318) -> str:
    """Return copy-and-paste instructions for Docker Compose or an application runtime."""
    key = target.lower().strip()
    if key in {"docker", "docker-compose", "compose"}:
        return generate_docker_compose_override(service_name, app_name, otel_port=otel_port)
    if key in LANGUAGE_GUIDES:
        g = LANGUAGE_GUIDES[key]
        return f"=== {g['title']} ===\n\n{g['zero_code']}\n\nNote: {g['sdk_note']}\n"
    available = ", ".join(["docker-compose", *LANGUAGE_GUIDES.keys()])
    raise ValueError(f"Unsupported integration target {target!r}. Supported: {available}")
