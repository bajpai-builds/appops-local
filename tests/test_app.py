"""Isolated unit and security tests for the Flask demo application."""

import math
import os
import secrets
import sys
import tempfile
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP_DIR))

import app as app_module  # noqa: E402


class DemoAppTestCase(unittest.TestCase):
    """Verify baseline endpoints, token auth, input validation, and error handling."""

    def setUp(self) -> None:
        self._saved_env = {
            k: os.environ.get(k)
            for k in ("SIMULATE_TOKEN", "DEMO_DELAY", "FAIL_FLAG_PATH")
        }
        self._saved_flag_path = app_module.app.config.get("FAIL_FLAG_PATH")
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.flag_path = os.path.join(self._tmp_dir.name, "demo-fail")
        app_module.app.config["FAIL_FLAG_PATH"] = self.flag_path

        self.valid_token = secrets.token_hex(32)
        os.environ["SIMULATE_TOKEN"] = self.valid_token
        os.environ.pop("DEMO_DELAY", None)
        self.client = app_module.app.test_client()

    def tearDown(self) -> None:
        for key, value in self._saved_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        app_module.app.config["FAIL_FLAG_PATH"] = self._saved_flag_path
        self._tmp_dir.cleanup()

    def test_index_returns_service_metadata(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        body = resp.get_json()
        self.assertEqual(body["service"], "cloud-incident-lab")
        self.assertIn("/health", body["endpoints"])

    def test_health_baseline_and_metrics_exposure(self) -> None:
        health_resp = self.client.get("/health")
        self.assertEqual(health_resp.status_code, 200)
        self.assertEqual(health_resp.get_json(), {"status": "ok"})

        metrics_resp = self.client.get("/metrics")
        self.assertEqual(metrics_resp.status_code, 200)
        text = metrics_resp.get_data(as_text=True)
        self.assertIn("demo_http_requests_total", text)
        self.assertIn("demo_http_request_duration_seconds", text)

    def test_simulate_endpoints_reject_missing_and_wrong_tokens(self) -> None:
        for path in ("/simulate/fail?enabled=1", "/simulate/slow?seconds=0"):
            with self.subTest(path=path, case="missing_header"):
                resp = self.client.post(path)
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.get_json(), {"error": "unauthorized"})

            with self.subTest(path=path, case="wrong_header"):
                resp = self.client.post(path, headers={"X-Sim-Token": "wrong-token"})
                self.assertEqual(resp.status_code, 401)
                self.assertEqual(resp.get_json(), {"error": "unauthorized"})

    def test_simulate_endpoints_fail_closed_on_missing_short_or_weak_server_token(self) -> None:
        for bad_token in ("", "short-token", "local-demo-only-change-me", "changeme"):
            with self.subTest(bad_token=bad_token):
                os.environ["SIMULATE_TOKEN"] = bad_token
                resp = self.client.post(
                    "/simulate/fail?enabled=1",
                    headers={"X-Sim-Token": bad_token or "anything"},
                )
                self.assertEqual(resp.status_code, 503)
                self.assertIn("error", resp.get_json())

    def test_simulate_fail_incident_and_recovery_workflow(self) -> None:
        headers = {"X-Sim-Token": self.valid_token}

        fail_resp = self.client.post("/simulate/fail?enabled=1", headers=headers)
        self.assertEqual(fail_resp.status_code, 200)
        self.assertEqual(fail_resp.get_json(), {"failure_enabled": True})

        health_fail = self.client.get("/health")
        self.assertEqual(health_fail.status_code, 503)
        self.assertEqual(health_fail.get_json(), {"status": "unhealthy"})

        # /metrics must remain reachable during a simulated /health outage.
        metrics_resp = self.client.get("/metrics")
        self.assertEqual(metrics_resp.status_code, 200)

        recover_resp = self.client.post("/simulate/fail?enabled=0", headers=headers)
        self.assertEqual(recover_resp.status_code, 200)
        self.assertEqual(recover_resp.get_json(), {"failure_enabled": False})

        health_ok = self.client.get("/health")
        self.assertEqual(health_ok.status_code, 200)
        self.assertEqual(health_ok.get_json(), {"status": "ok"})

    def test_simulate_fail_rejects_invalid_enabled_parameter(self) -> None:
        headers = {"X-Sim-Token": self.valid_token}
        for bad_val in ("banana", "true", "false", "", "2"):
            with self.subTest(enabled=bad_val):
                resp = self.client.post(
                    f"/simulate/fail?enabled={bad_val}", headers=headers
                )
                self.assertEqual(resp.status_code, 400)
                self.assertIn("error", resp.get_json())

    def test_simulate_slow_validates_bounds_and_non_finite_values(self) -> None:
        headers = {"X-Sim-Token": self.valid_token}
        for bad_sec in ("abc", "-0.1", "5.1", "nan", "inf", "-inf"):
            with self.subTest(seconds=bad_sec):
                resp = self.client.post(
                    f"/simulate/slow?seconds={bad_sec}", headers=headers
                )
                self.assertEqual(resp.status_code, 400)
                self.assertIn("error", resp.get_json())

        ok_resp = self.client.post("/simulate/slow?seconds=0.05", headers=headers)
        self.assertEqual(ok_resp.status_code, 200)
        self.assertTrue(math.isclose(ok_resp.get_json()["simulated_delay_seconds"], 0.05))

    def test_invalid_demo_delay_does_not_crash_health(self) -> None:
        for bad_delay in ("not-a-float", "nan", "inf"):
            with self.subTest(demo_delay=bad_delay):
                os.environ["DEMO_DELAY"] = bad_delay
                resp = self.client.get("/health")
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.get_json(), {"status": "ok"})

    def test_unknown_route_and_wrong_method_return_safe_json(self) -> None:
        not_found = self.client.get("/does-not-exist")
        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(not_found.get_json(), {"error": "not found"})

        wrong_method = self.client.get("/simulate/fail")
        self.assertEqual(wrong_method.status_code, 405)
        self.assertEqual(wrong_method.get_json(), {"error": "method not allowed"})


if __name__ == "__main__":
    unittest.main()
