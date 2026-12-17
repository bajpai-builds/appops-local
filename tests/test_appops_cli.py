"""CLI tests for AppOps Local commands using Click CliRunner and isolated temp workspaces."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from click.testing import CliRunner

from appops.cli.main import cli
from appops.ui.server import create_ui_app


class AppOpsCLITests(unittest.TestCase):
    def test_init_add_list_remove_and_integrate_flow(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "appops.yaml"

            res_init = runner.invoke(
                cli,
                [
                    "--config",
                    str(cfg_path),
                    "init",
                    "--non-interactive",
                    "--project",
                    "test-ws",
                    "--name",
                    "web-a",
                    "--type",
                    "website",
                    "--mode",
                    "url",
                    "--scope",
                    "local",
                    "--url",
                    "http://127.0.0.1:8092",
                    "--health-path",
                    "/index.html",
                ],
            )
            self.assertEqual(res_init.exit_code, 0, res_init.output)
            self.assertTrue(cfg_path.exists())

            res_add = runner.invoke(
                cli,
                [
                    "--config",
                    str(cfg_path),
                    "add",
                    "--name",
                    "public-site",
                    "--type",
                    "website",
                    "--mode",
                    "url",
                    "--scope",
                    "public",
                    "--url",
                    "https://example.org",
                    "--skip-dns-check",
                ],
            )
            self.assertEqual(res_add.exit_code, 0, res_add.output)

            res_list = runner.invoke(cli, ["--config", str(cfg_path), "list"])
            self.assertEqual(res_list.exit_code, 0, res_list.output)
            self.assertIn("web-a", res_list.output)
            self.assertIn("public-site", res_list.output)

            res_int = runner.invoke(
                cli,
                ["--config", str(cfg_path), "integrate", "--target", "docker-compose", "--app", "web-a", "--service", "app"],
            )
            self.assertEqual(res_int.exit_code, 0, res_int.output)
            self.assertIn("appops-local_appops-net", res_int.output)

            res_rm = runner.invoke(cli, ["--config", str(cfg_path), "remove", "--name", "public-site"])
            self.assertEqual(res_rm.exit_code, 0, res_rm.output)

    def test_control_ui_flask_endpoints(self) -> None:
        runner = CliRunner()
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "appops.yaml"
            res = runner.invoke(
                cli,
                [
                    "--config",
                    str(cfg_path),
                    "init",
                    "--non-interactive",
                    "--name",
                    "ui-demo",
                    "--scope",
                    "local",
                    "--url",
                    "http://127.0.0.1:8092",
                ],
            )
            self.assertEqual(res.exit_code, 0, res_init_out := res.output)

            with patch("appops.ui.server.get_status", return_value={"containers": [], "probes": {}, "active_alerts": []}), patch(
                "appops.ui.server.evaluate_app_sre",
                return_value={
                    "latest_probe_up": 1.0,
                    "avg_latency_ms_15m": 4.5,
                    "sli_percent": 100.0,
                    "error_budget_remaining_percent": 100.0,
                    "burn_rate": 0.0,
                },
            ):
                ui_app = create_ui_app(cfg_path, Path(tmp))
                client = ui_app.test_client()
                r_health = client.get("/health")
                self.assertEqual(r_health.status_code, 200)
                r_api = client.get("/api/overview")
                self.assertEqual(r_api.status_code, 200)
                self.assertEqual(r_api.get_json()["apps"][0]["name"], "ui-demo")
                r_html = client.get("/")
                self.assertEqual(r_html.status_code, 200)
                self.assertIn(b"ui-demo", r_html.data)


if __name__ == "__main__":
    unittest.main()
