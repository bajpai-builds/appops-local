"""Minimal OpenTelemetry SDK + structured logging helper for Flask apps."""

from __future__ import annotations

import logging
import os

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def configure_appops_telemetry(flask_app, service_name: str | None = None) -> None:
    """Enable OTLP HTTP tracing toward AppOps Local (127.0.0.1:4318 by default)."""
    svc = service_name or os.getenv("OTEL_SERVICE_NAME", "python-app")
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:4318").rstrip("/")
    provider = TracerProvider(resource=Resource.create({"service.name": svc}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces")))
    trace.set_tracer_provider(provider)
    FlaskInstrumentor().instrument_app(flask_app)
    logging.getLogger(svc).info("AppOps OpenTelemetry configured for %s -> %s", svc, endpoint)
