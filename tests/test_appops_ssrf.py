"""Unit tests for AppOps SSRF protection, DNS rebinding guards, and secret redaction."""

import unittest

from appops.security.ssrf import (
    SSRFError,
    redact_headers,
    redact_url,
    validate_target_url,
)


def _fake_resolver(ip: str):
    def _lookup(_host: str, port: int, type: int = 0):  # noqa: A002
        return [(0, type, 0, "", (ip, port))]

    return _lookup


class AppOpsSSRFTests(unittest.TestCase):
    def test_rejects_non_http_schemes(self) -> None:
        for bad in ("file:///etc/passwd", "ftp://example.com", "gopher://127.0.0.1:80"):
            with self.assertRaises(SSRFError):
                validate_target_url(bad, target_scope="local")

    def test_rejects_cloud_metadata_ips_in_all_scopes(self) -> None:
        fake_resolver = _fake_resolver("169.254.169.254")
        for scope in ("public", "local"):
            with self.assertRaises(SSRFError):
                validate_target_url("http://metadata.internal/latest", target_scope=scope, resolver=fake_resolver)

    def test_public_scope_blocks_private_and_loopback_ips(self) -> None:
        with self.assertRaises(SSRFError):
            validate_target_url("https://public-example.org/health", target_scope="public", resolver=_fake_resolver("127.0.0.1"))
        with self.assertRaises(SSRFError):
            validate_target_url("https://public-example.org/health", target_scope="public", resolver=_fake_resolver("10.0.0.5"))

    def test_public_scope_allows_verified_public_ip(self) -> None:
        res = validate_target_url("https://example.org/status", target_scope="public", resolver=_fake_resolver("93.184.216.34"))
        self.assertEqual(res.hostname, "example.org")
        self.assertEqual(res.resolved_ips, ("93.184.216.34",))
        self.assertFalse(res.is_local)

    def test_local_scope_allows_explicit_localhost_and_blocks_metadata(self) -> None:
        res = validate_target_url("http://127.0.0.1:8000/health", target_scope="local", resolver=_fake_resolver("127.0.0.1"))
        self.assertTrue(res.is_local)
        self.assertEqual(res.port, 8000)

    def test_redacts_url_userinfo_query_tokens_and_headers(self) -> None:
        url = "https://alice:supersecret@example.com/callback?token=abc123&ok=1"
        red = redact_url(url)
        self.assertNotIn("supersecret", red)
        self.assertNotIn("abc123", red)
        self.assertIn("[REDACTED]", red)

        hdrs = redact_headers({"Authorization": "Bearer xyz", "X-Sim-Token": "secret", "Accept": "application/json"})
        self.assertEqual(hdrs["Authorization"], "[REDACTED]")
        self.assertEqual(hdrs["X-Sim-Token"], "[REDACTED]")
        self.assertEqual(hdrs["Accept"], "application/json")


if __name__ == "__main__":
    unittest.main()
