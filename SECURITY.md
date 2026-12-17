# Security Policy

## Supported Versions

| Version | Status | Notes |
| :--- | :--- | :--- |
| `0.1.x` | Supported (MVP) | Initial public release (`v0.1.0`) |

## Security Model Summary

AppOps Local enforces local-first, defense-in-depth boundaries documented in [SECURITY_MODEL.md](SECURITY_MODEL.md):

- All published monitoring ports bind strictly to `127.0.0.1` by default.
- Outbound synthetic probes and smoke/functional tests validate URL schemes, resolve DNS before connecting, block cloud metadata endpoints (`169.254.0.0/16`), separate `public` from explicit `local` scopes, revalidate redirects, and strip authentication headers on cross-host redirects.
- Simulation endpoints (`/simulate/fail`, `/simulate/slow`) require an `X-Sim-Token` verified with `hmac.compare_digest` and reject default/weak tokens.
- Plaintext secret keys (`password`, `token`, `secret`, `api_key`) are rejected in `appops.yaml`.
- Public targets and `stress` k6 load profiles require explicit `--acknowledge-authorization`.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for suspected security vulnerabilities containing exploit payloads or sensitive data.

Instead:
1. Open a **Private Security Advisory** on this GitHub repository's **Security** tab (`Security -> Advisories -> Report a vulnerability`), or
2. Contact the repository maintainer privately via the GitHub profile contact listed on the repository owner's page.

Please include:
- Affected component (`appops/security/ssrf.py`, CLI, Docker Compose, etc.)
- Minimal reproduction steps using local/fictional targets only
- Expected vs. actual behavior
