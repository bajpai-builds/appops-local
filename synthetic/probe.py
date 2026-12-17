"""Independent synthetic URL probe exporting Prometheus metrics."""

from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import logging
import os
import threading
import time
import urllib.error
from urllib.parse import urlparse
import urllib.request
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, REGISTRY, generate_latest

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("incident_lab.synthetic")


@dataclass
class ProbeMetrics:
    """Prometheus metric collectors for the synthetic probe."""

    up: Gauge
    duration: Gauge
    failures: Counter


def create_metrics(registry: CollectorRegistry = REGISTRY) -> ProbeMetrics:
    """Create synthetic probe metrics attached to the given CollectorRegistry."""
    return ProbeMetrics(
        up=Gauge(
            "synthetic_url_up",
            "Last probe status (1=healthy)",
            registry=registry,
        ),
        duration=Gauge(
            "synthetic_probe_duration_seconds",
            "Last probe duration",
            registry=registry,
        ),
        failures=Counter(
            "synthetic_probe_failures_total",
            "Failed probes",
            registry=registry,
        ),
    )


def validate_target_url(url: str) -> str:
    """Validate that TARGET_URL uses HTTP or HTTPS with a valid host."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid TARGET_URL scheme or host: {url!r}")
    return url


def make_handler(registry: CollectorRegistry):
    """Build an HTTP request handler serving metrics from the supplied registry."""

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
) -> tuple[bool, str]:
    """Execute one synthetic HTTP check and update Prometheus metrics."""
    validate_target_url(url)
    start = time.monotonic()
    ok = False
    detail = "unknown"
    try:
        with opener(url, timeout=timeout) as response:
            status = (
                response.status
                if hasattr(response, "status")
                else response.getcode()
            )
            ok = status == 200
            detail = f"HTTP {status}"
    except urllib.error.HTTPError as exc:
        ok = False
        detail = f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError) as exc:
        ok = False
        detail = f"{type(exc).__name__}"
    except Exception as exc:
        ok = False
        detail = f"Unexpected {type(exc).__name__}"
        logger.exception("Unexpected error during synthetic probe")

    elapsed = time.monotonic() - start
    metrics.up.set(1 if ok else 0)
    metrics.duration.set(elapsed)
    if not ok:
        metrics.failures.inc()
    return ok, detail


def probe_loop(
    url: str,
    metrics: ProbeMetrics,
    interval: float = 5.0,
    stop_event: threading.Event | None = None,
) -> None:
    """Continuously poll target URL and log health state transitions."""
    last_state: bool | None = None
    while stop_event is None or not stop_event.is_set():
        try:
            ok, detail = probe_once(url, metrics)
            if ok != last_state:
                logger.info(
                    "Synthetic target state transition: %s -> %s (%s)",
                    "INIT" if last_state is None else ("UP" if last_state else "DOWN"),
                    "UP" if ok else "DOWN",
                    detail,
                )
                last_state = ok
        except Exception:
            logger.exception("Unhandled error in probe loop; continuing")
        if stop_event is not None:
            if stop_event.wait(interval):
                break
        else:
            time.sleep(interval)


def main() -> None:
    """Validate configuration, start background probe thread, and serve /metrics."""
    target_url = validate_target_url(
        os.getenv("TARGET_URL", "http://app:8000/health")
    )
    metrics = create_metrics(REGISTRY)
    logger.info("Starting synthetic probe for %s", target_url)
    thread = threading.Thread(
        target=probe_loop,
        args=(target_url, metrics, 5.0),
        daemon=True,
    )
    thread.start()
    server = ThreadingHTTPServer(("0.0.0.0", 9101), make_handler(REGISTRY))
    server.serve_forever()


if __name__ == "__main__":
    main()
