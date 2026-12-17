"""Structured-JSON-logging synthetic URL probe for the advanced SRE lab."""

from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import threading
import time
import urllib.error
from urllib.parse import urlparse
import urllib.request
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    REGISTRY,
    generate_latest,
)


class JsonFormatter(logging.Formatter):
    """Emit synthetic probe events as single-line JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": "synthetic-probe",
            "message": record.getMessage(),
            "target_url": getattr(record, "target_url", None),
            "detail": getattr(record, "detail", None),
            "duration_ms": getattr(record, "duration_ms", None),
        }
        return json.dumps({k: v for k, v in payload.items() if v is not None})


def _configure_logging() -> logging.Logger:
    log = logging.getLogger("incident_lab.advanced_synthetic")
    log.setLevel(logging.INFO)
    log.handlers.clear()
    fmt = JsonFormatter()
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    log.addHandler(sh)
    log_file = os.getenv("PROBE_LOG_FILE", "").strip()
    if log_file:
        try:
            parent = os.path.dirname(log_file)
            if parent:
                os.makedirs(parent, exist_ok=True)
            fh = logging.FileHandler(log_file, encoding="utf-8")
            fh.setFormatter(fmt)
            log.addHandler(fh)
        except OSError:
            log.warning("Could not open PROBE_LOG_FILE; continuing with stdout only")
    return log


logger = _configure_logging()


@dataclass
class ProbeMetrics:
    up: Gauge
    duration: Gauge
    failures: Counter


def create_metrics(registry: CollectorRegistry = REGISTRY) -> ProbeMetrics:
    return ProbeMetrics(
        up=Gauge("synthetic_url_up", "Last probe status (1=healthy)", registry=registry),
        duration=Gauge(
            "synthetic_probe_duration_seconds", "Last probe duration", registry=registry
        ),
        failures=Counter(
            "synthetic_probe_failures_total", "Failed probes", registry=registry
        ),
    )


def validate_target_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid TARGET_URL scheme or host: {url!r}")
    return url


def make_handler(registry: CollectorRegistry):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/metrics":
                self.send_error(404)
                return
            data = generate_latest(registry)
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            return

    return Handler


def probe_once(
    url: str,
    metrics: ProbeMetrics,
    opener=urllib.request.urlopen,
    timeout: float = 3.0,
) -> tuple[bool, str, float]:
    validate_target_url(url)
    start = time.monotonic()
    ok = False
    detail = "unknown"
    try:
        with opener(url, timeout=timeout) as response:
            status = (
                response.status if hasattr(response, "status") else response.getcode()
            )
            ok = status == 200
            detail = f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        ok = False
        detail = f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError) as exc:
        ok = False
        detail = type(exc).__name__
    except Exception as exc:
        ok = False
        detail = f"Unexpected {type(exc).__name__}"
        logger.exception("Unexpected probe error", extra={"target_url": url, "detail": detail})

    elapsed = time.monotonic() - start
    metrics.up.set(1 if ok else 0)
    metrics.duration.set(elapsed)
    if not ok:
        metrics.failures.inc()
    return ok, detail, elapsed


def probe_loop(
    url: str,
    metrics: ProbeMetrics,
    interval: float = 5.0,
    stop_event: threading.Event | None = None,
) -> None:
    last_state: bool | None = None
    while stop_event is None or not stop_event.is_set():
        try:
            ok, detail, elapsed = probe_once(url, metrics)
            if ok != last_state:
                logger.info(
                    "Synthetic target state transition: %s -> %s",
                    "INIT" if last_state is None else ("UP" if last_state else "DOWN"),
                    "UP" if ok else "DOWN",
                    extra={
                        "target_url": url,
                        "detail": detail,
                        "duration_ms": round(elapsed * 1000.0, 2),
                    },
                )
                last_state = ok
        except Exception:
            logger.exception("Unhandled error in probe loop", extra={"target_url": url})
        if stop_event is not None:
            if stop_event.wait(interval):
                break
        else:
            time.sleep(interval)


def main() -> None:
    target_url = validate_target_url(os.getenv("TARGET_URL", "http://app:8000/health"))
    metrics = create_metrics(REGISTRY)
    logger.info("Starting synthetic probe", extra={"target_url": target_url})
    threading.Thread(
        target=probe_loop, args=(target_url, metrics, 5.0), daemon=True
    ).start()
    ThreadingHTTPServer(("0.0.0.0", 9101), make_handler(REGISTRY)).serve_forever()


if __name__ == "__main__":
    main()
