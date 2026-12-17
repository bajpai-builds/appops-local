"""Unit tests for AppOps testing runner, authorization gates, reports, and SRE calculations."""

import json
import os
from pathlib import Path
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import unittest

from appops.sre.engine import calculate_slo_metrics, compute_incident_metrics
from appops.testing.runner import (
    TestExecutionError,
    run_functional_tests,
    run_k6_load_test,
    run_smoke_test,
    write_test_reports,
)


class _MiniHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status":"healthy"}')
            return
        if self.path == "/secret-echo":
            # Deliberately verify token is accepted but not leaked in reports
            tok = self.headers.get("X-Demo-Key", "")
            code = 200 if tok == "super-secret-value" else 401
            self.send_response(code)
            self.end_headers()
            self.wfile.write(b"ok" if code == 200 else b"denied")
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002
        return


class AppOpsTestingAndSRETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = HTTPServer(("127.0.0.1", 0), _MiniHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_smoke_and_functional_with_header_redaction_and_reports(self) -> None:
        os.environ["APPOPS_TEST_API_SECRET"] = "super-secret-value"
        try:
            app = {
                "name": "mini-local",
                "target_scope": "local",
                "base_url": f"http://127.0.0.1:{self.port}",
                "health_path": "/health",
                "expected_status": [200],
                "keyword": "healthy",
                "timeout_seconds": 3,
                "tests": [
                    {
                        "name": "auth-check",
                        "method": "GET",
                        "path": "/secret-echo",
                        "headers": {"X-Demo-Key": "${APPOPS_TEST_API_SECRET}"},
                        "expected_status": 200,
                        "expect_substring": "ok",
                    }
                ],
            }
            smoke = run_smoke_test(app)
            self.assertTrue(smoke["passed"], smoke)
            func = run_functional_tests(app)
            self.assertTrue(func["passed"], func)
            self.assertEqual(func["cases"][0]["headers_sent"]["X-Demo-Key"], "[REDACTED]")

            with tempfile.TemporaryDirectory() as tmp:
                paths = write_test_reports([smoke, func], tmp, name_prefix="unit")
                json_text = paths["json"].read_text(encoding="utf-8")
                html_text = paths["html"].read_text(encoding="utf-8")
                self.assertNotIn("super-secret-value", json_text)
                self.assertNotIn("super-secret-value", html_text)
                parsed = json.loads(json_text)
                self.assertEqual(parsed["passed"], 2)
        finally:
            os.environ.pop("APPOPS_TEST_API_SECRET", None)

    def test_public_and_stress_load_test_authorization_gates(self) -> None:
        public_app = {
            "name": "pub",
            "target_scope": "public",
            "mode": "url",
            "base_url": "https://example.org",
            "health_path": "/",
            "public_load_test_authorized": False,
        }
        with self.assertRaises(TestExecutionError):
            run_k6_load_test(public_app, ".", profile="baseline", acknowledge_authorization=False)

        local_app = {
            "name": "loc",
            "target_scope": "local",
            "mode": "url",
            "base_url": f"http://127.0.0.1:{self.port}",
            "health_path": "/health",
        }
        with self.assertRaises(TestExecutionError):
            run_k6_load_test(local_app, ".", profile="stress", acknowledge_authorization=False)

    def test_sre_slo_budget_and_incident_timing_math(self) -> None:
        slo = calculate_slo_metrics(0.995, slo_target_percent=99.0, window_days=7)
        self.assertTrue(slo["is_training_slo"])
        self.assertEqual(slo["sli_percent"], 99.5)
        self.assertEqual(slo["error_budget_remaining_percent"], 50.0)
        self.assertEqual(slo["burn_rate"], 0.5)

        timing = compute_incident_metrics(
            "2026-12-17T10:00:00Z",
            "2026-12-17T10:00:25Z",
            "2026-12-17T10:02:25Z",
        )
        self.assertEqual(timing["mttd_seconds"], 25.0)
        self.assertEqual(timing["mttr_seconds"], 120.0)
        self.assertEqual(timing["total_duration_seconds"], 145.0)


if __name__ == "__main__":
    unittest.main()
