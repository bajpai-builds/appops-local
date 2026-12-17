"""Unit tests for dynamic AppOps Compose, Prometheus, Blackbox, and Grafana artifact generation."""

import json
from pathlib import Path
import tempfile
import unittest
import yaml

from appops.config.schema import default_config, validate_app_entry
from appops.core.generator import generate_runtime_artifacts


class AppOpsGeneratorTests(unittest.TestCase):
    def test_generates_isolated_compose_prometheus_blackbox_and_templated_dashboard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = default_config("multi-app")
            cfg["applications"].append(
                validate_app_entry(
                    {
                        "name": "flask-api",
                        "type": "flask",
                        "mode": "url",
                        "target_scope": "local",
                        "base_url": "http://127.0.0.1:8000",
                        "health_path": "/health",
                        "metrics_path": "/metrics",
                    },
                    resolve_dns=False,
                )
            )
            rt = generate_runtime_artifacts(cfg, tmp)
            compose = yaml.safe_load((rt / "compose.yaml").read_text(encoding="utf-8"))
            services = compose["services"]

            # Localhost binding, non-privileged, no docker.sock
            for svc_name, svc in services.items():
                self.assertNotEqual(svc.get("privileged"), True, svc_name)
                for p in svc.get("ports", []):
                    self.assertTrue(str(p).startswith("127.0.0.1:"), p)
                for v in svc.get("volumes", []):
                    self.assertNotIn("docker.sock", str(v))

            prom = yaml.safe_load((rt / "prometheus/prometheus.yml").read_text(encoding="utf-8"))
            job_names = {j["job_name"] for j in prom["scrape_configs"]}
            self.assertIn("blackbox-flask-api", job_names)
            self.assertIn("metrics-flask-api", job_names)

            dash = json.loads((rt / "grafana/dashboards/appops-overview.json").read_text(encoding="utf-8"))
            templating_names = [t["name"] for t in dash.get("templating", {}).get("list", [])]
            self.assertIn("app", templating_names)


if __name__ == "__main__":
    unittest.main()
