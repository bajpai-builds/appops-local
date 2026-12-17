"""Demo Flask application for the Cloud Incident Response & Observability Lab."""

import hmac
import logging
import math
import os
import time
from flask import Flask, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("incident_lab.app")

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

app = Flask(__name__)
app.config["FAIL_FLAG_PATH"] = os.getenv("FAIL_FLAG_PATH", "/tmp/demo-fail")

REQUESTS = Counter("demo_http_requests_total", "Requests", ["route", "status"])
LATENCY = Histogram("demo_http_request_duration_seconds", "Request latency", ["route"])


def _parse_demo_delay() -> float:
    """Safely parse and clamp DEMO_DELAY environment variable to 0..5 seconds."""
    raw = os.getenv("DEMO_DELAY", "0").strip()
    if not raw:
        return 0.0
    try:
        val = float(raw)
    except ValueError:
        logger.warning("Ignoring invalid non-numeric DEMO_DELAY value")
        return 0.0
    if not math.isfinite(val):
        logger.warning("Ignoring non-finite DEMO_DELAY value")
        return 0.0
    return max(0.0, min(val, 5.0))


def _is_valid_configured_token(token: str | None) -> bool:
    """Ensure SIMULATE_TOKEN is set, sufficiently long, and not a known placeholder."""
    if not token:
        return False
    stripped = token.strip()
    if len(stripped) < MIN_TOKEN_LENGTH:
        return False
    if stripped.lower() in WEAK_TOKENS:
        return False
    return True


def _require_sim_token():
    """Verify X-Sim-Token header against SIMULATE_TOKEN using constant-time comparison."""
    configured = os.getenv("SIMULATE_TOKEN", "")
    if not _is_valid_configured_token(configured):
        logger.error("Simulation endpoint called while SIMULATE_TOKEN is missing or weak")
        return (
            jsonify(
                error="simulation endpoint unavailable: SIMULATE_TOKEN is not configured securely"
            ),
            503,
        )

    provided = request.headers.get("X-Sim-Token", "")
    if not provided or not hmac.compare_digest(provided, configured):
        logger.warning("Rejected unauthorized simulation request on %s", request.path)
        return jsonify(error="unauthorized"), 401

    return None


@app.get("/")
def index():
    """Return service metadata and available endpoints."""
    return jsonify(
        service="cloud-incident-lab",
        endpoints=[
            "/health",
            "/metrics",
            "/simulate/fail?enabled=1",
            "/simulate/slow?seconds=2",
        ],
    )


@app.get("/health")
def health():
    """Return HTTP 200 when healthy or HTTP 503 when the demo failure flag exists."""
    start = time.monotonic()
    flag_path = app.config.get("FAIL_FLAG_PATH", "/tmp/demo-fail")
    fail = os.path.exists(flag_path)
    delay = _parse_demo_delay()
    if delay > 0:
        time.sleep(delay)
    status = 503 if fail else 200
    REQUESTS.labels("/health", str(status)).inc()
    LATENCY.labels("/health").observe(time.monotonic() - start)
    return jsonify(status="unhealthy" if fail else "ok"), status


@app.get("/metrics")
def metrics():
    """Expose Prometheus metrics in text exposition format."""
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.post("/simulate/fail")
def toggle_fail():
    """Enable or disable the demo-only failure flag after authenticating."""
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

    flag_path = app.config.get("FAIL_FLAG_PATH", "/tmp/demo-fail")
    try:
        if enabled:
            with open(flag_path, "w", encoding="utf-8"):
                pass
        elif os.path.exists(flag_path):
            os.remove(flag_path)
    except OSError:
        logger.exception("Failed to update demo failure flag")
        return jsonify(error="unable to update failure simulation state"), 500

    logger.info("Demo failure state updated: failure_enabled=%s", enabled)
    return jsonify(failure_enabled=enabled), 200


@app.post("/simulate/slow")
def toggle_slow():
    """Simulate a bounded 0..5 second delay on this endpoint only."""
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

    # Demo only: delays only this request without altering server or /health behavior.
    logger.info("Simulating endpoint delay for %.2f seconds", val)
    time.sleep(val)
    return jsonify(simulated_delay_seconds=val), 200


@app.errorhandler(404)
def handle_not_found(_err):
    """Return safe JSON for unknown routes."""
    return jsonify(error="not found"), 404


@app.errorhandler(405)
def handle_method_not_allowed(_err):
    """Return safe JSON for unsupported HTTP methods."""
    return jsonify(error="method not allowed"), 405


@app.errorhandler(500)
def handle_internal_error(_err):
    """Return safe JSON without tracebacks on unexpected errors."""
    return jsonify(error="internal server error"), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
