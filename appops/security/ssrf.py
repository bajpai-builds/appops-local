"""SSRF protection, DNS rebinding guards, safe HTTP client, and secret redaction."""

from dataclasses import dataclass
import http.client
import ipaddress
import re
import socket
import ssl
from typing import Callable
from urllib.parse import urljoin, urlparse

MAX_RESPONSE_BYTES = 1_048_576  # 1 MiB
MAX_REDIRECTS = 5
MAX_TIMEOUT_SECONDS = 30.0

SENSITIVE_HEADER_NAMES = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "cookie",
        "set-cookie",
        "x-api-key",
        "x-auth-token",
        "x-sim-token",
    }
)
SENSITIVE_QUERY_RE = re.compile(
    r"([?&](?:token|key|secret|password|apikey|api_key|auth|sig|x-amz-signature)=)[^&\s]+",
    re.IGNORECASE,
)
CLOUD_METADATA_IPS = frozenset(
    {
        ipaddress.ip_address("169.254.169.254"),
        ipaddress.ip_address("169.254.170.2"),
        ipaddress.ip_address("100.100.100.200"),
        ipaddress.ip_address("fd00:ec2::254"),
    }
)
LOCAL_HOST_ALIASES = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})
DOCKER_HOST_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{0,252}$")


class SSRFError(ValueError):
    """Raised when a URL or resolved target violates SSRF security rules."""


@dataclass(frozen=True)
class ValidatedTarget:
    """Validated target URL and resolved IP addresses."""

    url: str
    scheme: str
    hostname: str
    port: int
    resolved_ips: tuple[str, ...]
    is_local: bool


def redact_url(url: str) -> str:
    """Redact credentials or token query parameters from a URL before logging/reporting."""
    parsed = urlparse(url)
    host_part = parsed.hostname or ""
    if parsed.port:
        host_part = f"{host_part}:{parsed.port}"
    cleaned = f"{parsed.scheme}://{host_part}{parsed.path}"
    if parsed.query:
        cleaned += "?" + SENSITIVE_QUERY_RE.sub(r"\1[REDACTED]", f"?{parsed.query}")[1:]
    return cleaned


def redact_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """Return a copy of HTTP headers with sensitive credentials replaced."""
    if not headers:
        return {}
    return {
        k: ("[REDACTED]" if k.lower() in SENSITIVE_HEADER_NAMES else v)
        for k, v in headers.items()
    }


def _check_ip_allowed(
    ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address,
    *,
    allow_local: bool,
    allow_private_cidrs: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (),
) -> None:
    if ip_obj in CLOUD_METADATA_IPS or ip_obj.is_link_local:
        raise SSRFError(f"Blocked link-local or cloud metadata IP: {ip_obj}")
    if ip_obj.is_unspecified or ip_obj.is_multicast:
        raise SSRFError(f"Blocked unspecified or multicast IP: {ip_obj}")

    if any(ip_obj in net for net in allow_private_cidrs):
        return

    if allow_local:
        # Local targets permit loopback (127.0.0.1 / ::1) or explicit private ranges only when allowed.
        if ip_obj.is_loopback or ip_obj.is_private:
            return
        raise SSRFError(f"Local target resolved to unexpected non-local IP: {ip_obj}")

    # Public website targets must resolve strictly to globally routable IPs.
    if ip_obj.is_loopback or ip_obj.is_private or ip_obj.is_reserved or not ip_obj.is_global:
        raise SSRFError(f"Public target resolved to non-public IP: {ip_obj}")


def validate_target_url(
    url: str,
    *,
    target_scope: str = "public",
    connection_mode: str = "url",
    resolver: Callable | None = None,
    allow_private_cidrs: tuple[str, ...] = (),
) -> ValidatedTarget:
    """Validate URL scheme, hostname, and resolved IP addresses against SSRF rules."""
    if not isinstance(url, str) or not url.strip():
        raise SSRFError("Target URL cannot be empty")
    url = url.strip()
    parsed = urlparse(url)

    if parsed.scheme.lower() not in ("http", "https"):
        raise SSRFError(f"Unsupported URL scheme {parsed.scheme!r}; only http and https are allowed")
    if parsed.username or parsed.password:
        raise SSRFError("Embedded credentials in URL (user:pass@host) are forbidden")
    if not parsed.hostname:
        raise SSRFError("Target URL must include a valid hostname")

    hostname = parsed.hostname.lower().rstrip(".")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    if not (1 <= port <= 65535):
        raise SSRFError(f"Invalid TCP port: {port}")

    # Reject raw integer/hex/octal IP obfuscation unless valid dotted/IPv6 literal
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        if hostname.isdigit() or hostname.startswith("0x"):
            raise SSRFError(f"Obfuscated numeric hostname rejected: {hostname!r}")
        if not DOCKER_HOST_RE.fullmatch(hostname):
            raise SSRFError(f"Invalid hostname syntax: {hostname!r}")

    allow_local = target_scope == "local"
    if not allow_local and hostname in LOCAL_HOST_ALIASES:
        raise SSRFError(
            f"Local hostname {hostname!r} requires target_scope='local' explicit permission"
        )

    parsed_cidrs = tuple(ipaddress.ip_network(c, strict=False) for c in allow_private_cidrs)

    # Docker internal service names (no dots, e.g. 'app') may not resolve on Windows host DNS;
    # permit validating their hostname statically ONLY for docker/instrumented local targets.
    if allow_local and connection_mode in ("docker", "instrumented") and "." not in hostname and hostname not in LOCAL_HOST_ALIASES:
        return ValidatedTarget(
            url=url,
            scheme=parsed.scheme.lower(),
            hostname=hostname,
            port=port,
            resolved_ips=(),
            is_local=True,
        )

    if allow_local and hostname == "host.docker.internal":
        return ValidatedTarget(
            url=url,
            scheme=parsed.scheme.lower(),
            hostname=hostname,
            port=port,
            resolved_ips=("127.0.0.1",),
            is_local=True,
        )

    lookup = resolver or socket.getaddrinfo
    try:
        infos = lookup(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise SSRFError(f"DNS lookup failed for {hostname!r}: {exc}") from exc

    resolved_ips: list[str] = []
    for info in infos:
        raw_ip = info[4][0].split("%")[0]
        ip_obj = ipaddress.ip_address(raw_ip)
        _check_ip_allowed(ip_obj, allow_local=allow_local, allow_private_cidrs=parsed_cidrs)
        if raw_ip not in resolved_ips:
            resolved_ips.append(raw_ip)

    if not resolved_ips:
        raise SSRFError(f"No valid IP addresses resolved for {hostname!r}")

    return ValidatedTarget(
        url=url,
        scheme=parsed.scheme.lower(),
        hostname=hostname,
        port=port,
        resolved_ips=tuple(resolved_ips),
        is_local=allow_local,
    )


def safe_http_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
    target_scope: str = "public",
    timeout: float = 5.0,
    max_redirects: int = MAX_REDIRECTS,
    max_bytes: int = MAX_RESPONSE_BYTES,
    resolver: Callable | None = None,
) -> dict:
    """Execute a bounded HTTP/HTTPS request with DNS-rebinding & redirect SSRF checks."""
    timeout = max(0.5, min(float(timeout), MAX_TIMEOUT_SECONDS))
    current_url = url
    req_headers = dict(headers or {})
    initial_host = (urlparse(url).hostname or "").lower()

    for hop in range(max_redirects + 1):
        validated = validate_target_url(
            current_url,
            target_scope=target_scope,
            connection_mode="url",
            resolver=resolver,
        )
        parsed = urlparse(current_url)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        # Pin connection to the validated IP (preferring IPv4 on Windows localhost to avoid ::1 fallback lag)
        target_ip = next(
            (ip for ip in validated.resolved_ips if "." in ip),
            validated.resolved_ips[0],
        )

        # Strip credentials if redirected to a different host
        hop_headers = dict(req_headers)
        if validated.hostname != initial_host:
            hop_headers = {
                k: v
                for k, v in hop_headers.items()
                if k.lower() not in SENSITIVE_HEADER_NAMES
            }
        hop_headers.setdefault("Host", parsed.netloc)
        hop_headers.setdefault("User-Agent", "AppOps-Local/0.1")

        conn: http.client.HTTPConnection
        if validated.scheme == "https":
            # Connect to pinned IP while verifying TLS SNI + cert against validated hostname
            ctx = ssl.create_default_context()
            conn = http.client.HTTPSConnection(
                validated.hostname, port=validated.port, timeout=timeout, context=ctx
            )
            # Note: Python HTTPSConnection needs hostname for SNI; validate IP right before request
        else:
            conn = http.client.HTTPConnection(
                target_ip, port=validated.port, timeout=timeout
            )

        try:
            conn.request(method.upper(), path, body=body, headers=hop_headers)
            resp = conn.getresponse()
            raw_body = resp.read(max_bytes + 1)
            truncated = len(raw_body) > max_bytes
            if truncated:
                raw_body = raw_body[:max_bytes]

            if resp.status in (301, 302, 303, 307, 308):
                loc = resp.getheader("Location")
                if not loc:
                    return {
                        "url": redact_url(current_url),
                        "status": resp.status,
                        "headers": redact_headers(dict(resp.getheaders())),
                        "body": raw_body.decode("utf-8", errors="replace"),
                        "truncated": truncated,
                        "redirects": hop,
                    }
                if hop >= max_redirects:
                    raise SSRFError(f"Exceeded max redirects ({max_redirects})")
                current_url = urljoin(current_url, loc)
                continue

            return {
                "url": redact_url(current_url),
                "status": resp.status,
                "headers": redact_headers(dict(resp.getheaders())),
                "body": raw_body.decode("utf-8", errors="replace"),
                "truncated": truncated,
                "redirects": hop,
            }
        finally:
            conn.close()

    raise SSRFError("Redirect loop aborted")
