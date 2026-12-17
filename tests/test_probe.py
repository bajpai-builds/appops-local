"""Isolated unit and security tests for the synthetic URL probe."""

from http.server import ThreadingHTTPServer
import io
import sys
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from prometheus_client import CollectorRegistry

SYNTHETIC_DIR = Path(__file__).resolve().parent.parent / "synthetic"
sys.path.insert(0, str(SYNTHETIC_DIR))

import probe as probe_module  # noqa: E402


class _FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class SyntheticProbeTestCase(unittest.TestCase):
    """Verify URL validation, 200/503/timeout/exception handling, and /metrics server."""

    def setUp(self) -> None:
        self.registry = CollectorRegistry()
        self.metrics = probe_module.create_metrics(self.registry)

    def test_validate_target_url(self) -> None:
        self.assertEqual(
            probe_module.validate_target_url("http://app:8000/health"),
            "http://app:8000/health",
        )
        self.assertEqual(
            probe_module.validate_target_url("https://localhost:8443/health"),
            "https://localhost:8443/health",
        )
        for bad_url in ("file:///etc/passwd", "ftp://example.com/health", "not-a-url", "http://"):
            with self.subTest(bad_url=bad_url):
                with self.assertRaises(ValueError):
                    probe_module.validate_target_url(bad_url)

    def test_probe_once_http_200(self) -> None:
        ok, detail = probe_module.probe_once(
            "http://app:8000/health",
            self.metrics,
            opener=lambda url, timeout=3.0: _FakeResponse(200),
        )
        self.assertTrue(ok)
        self.assertEqual(detail, "HTTP 200")
        self.assertEqual(self.registry.get_sample_value("synthetic_url_up"), 1.0)
        self.assertEqual(
            self.registry.get_sample_value("synthetic_probe_failures_total"), 0.0
        )

    def test_probe_once_http_503(self) -> None:
        def raise_503(url, timeout=3.0):
            raise urllib.error.HTTPError(
                url, 503, "Service Unavailable", {}, io.BytesIO(b"")
            )

        ok, detail = probe_module.probe_once(
            "http://app:8000/health",
            self.metrics,
            opener=raise_503,
        )
        self.assertFalse(ok)
        self.assertEqual(detail, "HTTP 503")
        self.assertEqual(self.registry.get_sample_value("synthetic_url_up"), 0.0)
        self.assertEqual(
            self.registry.get_sample_value("synthetic_probe_failures_total"), 1.0
        )

    def test_probe_once_timeout_and_unexpected_exception(self) -> None:
        def raise_timeout(url, timeout=3.0):
            raise TimeoutError("timed out")

        ok1, detail1 = probe_module.probe_once(
            "http://app:8000/health",
            self.metrics,
            opener=raise_timeout,
        )
        self.assertFalse(ok1)
        self.assertEqual(detail1, "TimeoutError")
        self.assertEqual(self.registry.get_sample_value("synthetic_url_up"), 0.0)
        self.assertEqual(
            self.registry.get_sample_value("synthetic_probe_failures_total"), 1.0
        )

        def raise_unexpected(url, timeout=3.0):
            raise RuntimeError("simulated unexpected failure")

        ok2, detail2 = probe_module.probe_once(
            "http://app:8000/health",
            self.metrics,
            opener=raise_unexpected,
        )
        self.assertFalse(ok2)
        self.assertEqual(detail2, "Unexpected RuntimeError")
        self.assertEqual(self.registry.get_sample_value("synthetic_url_up"), 0.0)
        self.assertEqual(
            self.registry.get_sample_value("synthetic_probe_failures_total"), 2.0
        )

    def test_probe_loop_survives_unexpected_exception(self) -> None:
        stop_event = threading.Event()
        calls = {"count": 0}
        orig_probe_once = probe_module.probe_once

        def flaky_probe_once(url, metrics, opener=urllib.request.urlopen, timeout=3.0):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("simulated loop exception")
            stop_event.set()
            return orig_probe_once(
                url,
                metrics,
                opener=lambda u, timeout=3.0: _FakeResponse(200),
                timeout=timeout,
            )

        probe_module.probe_once = flaky_probe_once
        try:
            probe_module.probe_loop(
                "http://app:8000/health",
                self.metrics,
                interval=0.01,
                stop_event=stop_event,
            )
        finally:
            probe_module.probe_once = orig_probe_once

        self.assertEqual(calls["count"], 2)
        self.assertEqual(self.registry.get_sample_value("synthetic_url_up"), 1.0)

    def test_metrics_http_handler(self) -> None:
        self.metrics.up.set(1)
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), probe_module.make_handler(self.registry)
        )
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/metrics", timeout=2
            ) as resp:
                self.assertEqual(resp.status, 200)
                body = resp.read().decode("utf-8")
                self.assertIn("synthetic_url_up 1.0", body)

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/other", timeout=2)
            self.assertEqual(ctx.exception.code, 404)
            ctx.exception.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
