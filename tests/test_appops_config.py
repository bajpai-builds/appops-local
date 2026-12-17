"""Unit tests for declarative appops.yaml validation and secret rejection."""

from pathlib import Path
import tempfile
import unittest
import yaml

from appops.config.schema import ConfigError, default_config, load_and_validate_config, save_config


class AppOpsConfigTests(unittest.TestCase):
    def test_default_config_saves_and_loads_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "appops.yaml"
            cfg = default_config("demo-proj")
            cfg["applications"].append(
                {
                    "name": "sample-web",
                    "type": "website",
                    "mode": "url",
                    "target_scope": "local",
                    "base_url": "http://127.0.0.1:8092",
                    "health_path": "/index.html",
                }
            )
            save_config(cfg, p)
            loaded = load_and_validate_config(p, resolve_dns=False)
            self.assertEqual(loaded["project"], "demo-proj")
            self.assertEqual(loaded["applications"][0]["name"], "sample-web")

    def test_rejects_plaintext_secrets_in_yaml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "appops.yaml"
            p.write_text(
                yaml.safe_dump(
                    {
                        "project": "demo-proj",
                        "applications": [
                            {
                                "name": "api",
                                "type": "flask",
                                "mode": "url",
                                "target_scope": "local",
                                "base_url": "http://127.0.0.1:8000",
                                "token": "hardcoded-bad",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_and_validate_config(p, resolve_dns=False)

    def test_rejects_docker_mode_with_public_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "appops.yaml"
            p.write_text(
                yaml.safe_dump(
                    {
                        "project": "demo-proj",
                        "applications": [
                            {
                                "name": "remote",
                                "type": "nodejs",
                                "mode": "docker",
                                "target_scope": "public",
                                "base_url": "https://example.org",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_and_validate_config(p, resolve_dns=False)


if __name__ == "__main__":
    unittest.main()
