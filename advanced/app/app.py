"""Advanced SRE Flask application with JSON logging, OpenTelemetry tracing, and SLO metrics."""

from datetime import datetime, timezone
import hmac
import json
import logging
import math
import os
import re
import time
import uuid

from flask import Flask, g, jsonify, request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.flask import FlaskInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

SERVICE_NAME = os.getenv("OTEL_SERVICE_NAME", "cloud-incident-lab-advanced")
MIN_TOKEN_LENGTH = 24
WEAK_TOKENS = frozenset(
    {
        "",
        "changeme",
        "change-me",
        "local-demo-only-change-me",
        "password",
        "token",
        "secret",
        "placeholder",
        "example",
        "admin",
        "test",
        "123456",
        "replace-me",
        "replace-me-with-random-string",
    }
)
KNOWN_ROUTES = frozenset(
    {
        "/",
        "/health",
        "/metrics",
        "/api/workflow",
        "/simulate/fail",
        "/simulate/slow",
        "/simulate/dependency",
        "/simulate/error500",
    }
)
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class JsonFormatter(logging.Formatter):
    """Format log records as single-line JSON with trace and request correlation."""

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        ctx = span.get_span_context() if span else None
        trace_id = (
            format(ctx.trace_id, "032x") if ctx and ctx.is_valid else None
        )
        span_id = (
            format(ctx.span_id, "016x") if ctx and ctx.is_valid else None
        )
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": SERVICE_NAME,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "trace_id": trace_id,
            "span_id": span_id,
            "route": getattr(record, "route", None),
            "status_code": getattr(record, "status_code", None),
            "duration_ms": getattr(record, "duration_ms", None),
        }
        if record.exc_info:
            exc_type, exc_val, _ = record.exc_info
            payload["exception_type"] = exc_type.__name__ if exc_type else None
            payload["exception_message"] = str(exc_val) if exc_val else None
        return json.dumps({k: v for k, v in payload.items() if v is not None})


def _configure_logging() -> logging.Logger:
    root = logging.getLogger("incident_lab.advanced")
    root.setLevel(logging.INFO)
    root.handlers.clear()
    formatter = JsonFormatter()

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    log_file = os.getenv("APP_LOG_FILE", "").strip()
    if log_file:
        try:
            parent = os.path.dirname(log_file)
            if parent:
                os.makedirs(parent, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError:
            root.warning("Could not open APP_LOG_FILE; continuing with stdout only")
    return root


logger = _configure_logging()


def _configure_tracing(flask_app: Flask) -> trace.Tracer:
    resource = Resource.create({"service.name": SERVICE_NAME})
    provider = TracerProvider(resource=resource)
    otlp_endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
    if otlp_endpoint:
        exporter = OTLPSpanExporter(endpoint=otlp_endpoint, timeout=3)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    FlaskInstrumentor().instrument_app(flask_app)
    return trace.get_tracer(SERVICE_NAME)


app = Flask(__name__)
app.config["FAIL_FLAG_PATH"] = os.getenv("FAIL_FLAG_PATH", "/tmp/demo-fail")
app.config["DEP_FLAG_PATH"] = os.getenv("DEP_FLAG_PATH", "/tmp/demo-dep-fail")
tracer = _configure_tracing(app)

# Existing core metrics preserved for backward compatibility
REQUESTS = Counter("demo_http_requests_total", "Requests", ["route", "status"])
LATENCY = Histogram("demo_http_request_duration_seconds", "Request latency", ["route"])

# Advanced SRE metrics with strictly bounded label values
HTTP_REQUESTS = Counter(
    "http_requests_total",
    "Total HTTP requests by service, method, bounded route, and status",
    ["service", "method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency distribution in seconds",
    ["service", "method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
DEP_CHECKS = Counter(
    "dependency_checks_total",
    "Internal workflow dependency check counts",
    ["dependency", "status"],
)


def _bounded_route() -> str:
    path = request.path
    return path if path in KNOWN_ROUTES else "/other"


def _current_trace_id() -> str | None:
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    return format(ctx.trace_id, "032x") if ctx and ctx.is_valid else None


def _parse_demo_delay() -> float:
    raw = os.getenv("DEMO_DELAY", "0").strip()
    if not raw:
        return 0.0
    try:
        val = float(raw)
    except ValueError:
        return 0.0
    if not math.isfinite(val):
        return 0.0
    return max(0.0, min(val, 5.0))


def _is_valid_configured_token(token: str | None) -> bool:
    if not token:
        return False
    stripped = token.strip()
    return len(stripped) >= MIN_TOKEN_LENGTH and stripped.lower() not in WEAK_TOKENS


def _require_sim_token():
    configured = os.getenv("SIMULATE_TOKEN", "")
    if not _is_valid_configured_token(configured):
        logger.error(
            "Simulation endpoint unavailable due to missing or weak SIMULATE_TOKEN",
            extra={"request_id": getattr(g, "request_id", None), "route": _bounded_route()},
        )
        return (
            jsonify(
                error="simulation endpoint unavailable: SIMULATE_TOKEN is not configured securely"
            ),
            503,
        )
    provided = request.headers.get("X-Sim-Token", "")
    if not provided or not hmac.compare_digest(provided, configured):
        logger.warning(
            "Rejected unauthorized simulation request",
            extra={"request_id": getattr(g, "request_id", None), "route": _bounded_route()},
        )
        return jsonify(error="unauthorized"), 401
    return None


@app.before_request
def _start_request():
    g.start_time = time.monotonic()
    incoming = request.headers.get("X-Request-ID", "").strip()
    g.request_id = incoming if REQUEST_ID_RE.fullmatch(incoming) else uuid.uuid4().hex


@app.after_request
def _record_request(response):
    route = _bounded_route()
    duration = max(0.0, time.monotonic() - getattr(g, "start_time", time.monotonic()))
    if route != "/metrics":
        HTTP_REQUESTS.labels(
            SERVICE_NAME, request.method, route, str(response.status_code)
        ).inc()
        HTTP_LATENCY.labels(SERVICE_NAME, request.method, route).observe(duration)
        logger.info(
            "HTTP request completed",
            extra={
                "request_id": getattr(g, "request_id", None),
                "route": route,
                "status_code": response.status_code,
                "duration_ms": round(duration * 1000.0, 2),
            },
        )
    response.headers["X-Request-ID"] = getattr(g, "request_id", "")
    trace_id = _current_trace_id()
    if trace_id:
        response.headers["X-Trace-ID"] = trace_id
    return response


@app.get("/")
def index():
    return jsonify(
        service=SERVICE_NAME,
        endpoints=[
            "/health",
            "/metrics",
            "/api/workflow",
            "/simulate/fail?enabled=1",
            "/simulate/slow?seconds=2",
            "/simulate/dependency?enabled=1",
            "/simulate/error500",
        ],
    )


@app.get("/health")
def health():
    start = time.monotonic()
    fail = os.path.exists(app.config.get("FAIL_FLAG_PATH", "/tmp/demo-fail"))
    delay = _parse_demo_delay()
    if delay > 0:
        time.sleep(delay)
    status = 503 if fail else 200
    REQUESTS.labels("/health", str(status)).inc()
    LATENCY.labels("/health").observe(time.monotonic() - start)
    return jsonify(status="unhealthy" if fail else "ok"), status


@app.get("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.get("/api/workflow")
def workflow():
    """Demonstrate multi-span distributed tracing and dependency error correlation."""
    fail_dep = (
        request.args.get("fail_dep") == "1"
        or os.path.exists(app.config.get("DEP_FLAG_PATH", "/tmp/demo-dep-fail"))
    )
    with tracer.start_as_current_span("validate_request") as val_span:
        val_span.set_attribute("workflow.request_id", g.request_id)
        val_span.set_attribute("workflow.fail_dep_requested", fail_dep)
        time.sleep(0.005)

    with tracer.start_as_current_span("inventory_lookup") as inv_span:
        inv_span.set_attribute("inventory.item", "demo-widget")
        inv_span.set_attribute("inventory.available", True)
        DEP_CHECKS.labels("inventory", "ok").inc()
        time.sleep(0.01)

    with tracer.start_as_current_span("downstream_dependency") as dep_span:
        dep_span.set_attribute("dependency.name", "simulated-payment-service")
        time.sleep(0.015)
        if fail_dep:
            err = RuntimeError("downstream payment service returned HTTP 503")
            dep_span.record_exception(err)
            dep_span.set_status(Status(StatusCode.ERROR, str(err)))
            DEP_CHECKS.labels("downstream", "error").inc()
            logger.error(
                "Downstream dependency failure in workflow",
                extra={"request_id": g.request_id, "route": "/api/workflow"},
                exc_info=(type(err), err, None),
            )
            return (
                jsonify(
                    status="degraded",
                    failed_component="downstream_dependency",
                    error="downstream dependency unavailable",
                    request_id=g.request_id,
                    trace_id=_current_trace_id(),
                ),
                502,
            )
        DEP_CHECKS.labels("downstream", "ok").inc()

    return (
        jsonify(
            status="completed",
            steps=["validate_request", "inventory_lookup", "downstream_dependency"],
            request_id=g.request_id,
            trace_id=_current_trace_id(),
        ),
        200,
    )


def _toggle_flag(flag_key: str, label: str):
    auth_error = _require_sim_token()
    if auth_error is not None:
        return auth_error
    raw_enabled = request.args.get("enabled")
    if raw_enabled is None:
        enabled = True
    elif raw_enabled in ("0", "1"):
        enabled = raw_enabled == "1"
    else:
        return jsonify(error="enabled must be '0' or '1'"), 400

    flag_path = app.config[flag_key]
    try:
        if enabled:
            with open(flag_path, "w", encoding="utf-8"):
                pass
        elif os.path.exists(flag_path):
            os.remove(flag_path)
    except OSError:
        logger.exception("Failed updating simulation flag", extra={"request_id": g.request_id})
        return jsonify(error="unable to update simulation state"), 500

    logger.info(
        "%s updated: enabled=%s",
        label,
        enabled,
        extra={"request_id": g.request_id, "route": _bounded_route()},
    )
    return jsonify({label: enabled}), 200


@app.post("/simulate/fail")
def toggle_fail():
    return _toggle_flag("FAIL_FLAG_PATH", "failure_enabled")


@app.post("/simulate/dependency")
def toggle_dependency():
    return _toggle_flag("DEP_FLAG_PATH", "dependency_failure_enabled")


@app.post("/simulate/slow")
def toggle_slow():
    auth_error = _require_sim_token()
    if auth_error is not None:
        return auth_error
    seconds = request.args.get("seconds", "2")
    try:
        val = float(seconds)
    except ValueError:
        return jsonify(error="invalid seconds"), 400
    if not math.isfinite(val) or not (0.0 <= val <= 5.0):
        return jsonify(error="seconds must be a finite number between 0 and 5"), 400
    time.sleep(val)
    return jsonify(simulated_delay_seconds=val), 200


@app.post("/simulate/error500")
def simulate_error500():
    auth_error = _require_sim_token()
    if auth_error is not None:
        return auth_error
    with tracer.start_as_current_span("simulated_internal_failure") as span:
        err = RuntimeError("controlled HTTP 500 fault injection")
        span.record_exception(err)
        span.set_status(Status(StatusCode.ERROR, str(err)))
        logger.error(
            "Controlled HTTP 500 triggered",
            extra={"request_id": g.request_id, "route": "/simulate/error500"},
            exc_info=(type(err), err, None),
        )
    return (
        jsonify(
            error="internal server error",
            request_id=g.request_id,
            trace_id=_current_trace_id(),
        ),
        500,
    )


@app.errorhandler(404)
def handle_not_found(_err):
    return jsonify(error="not found", request_id=getattr(g, "request_id", None)), 404


@app.errorhandler(405)
def handle_method_not_allowed(_err):
    return (
        jsonify(error="method not allowed", request_id=getattr(g, "request_id", None)),
        405,
    )


@app.errorhandler(500)
def handle_internal_error(_err):
    return (
        jsonify(error="internal server error", request_id=getattr(g, "request_id", None)),
        500,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
