"""Polite HTTP client: identification, per-host rate limit, backoff, stop on refusal, robots.txt.

Links come from strangers' pages, so every request, including each redirect hop, may only reach a public
address, and answers are cut off at a size limit while they download.
"""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable, Iterable
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from . import USER_AGENT

BLOCK_STATUSES = frozenset({401, 403, 429})
MAX_BYTES = 5_000_000
MAX_REDIRECTS = 5


class SourceBlocked(Exception):
    """The source refused us. Do not ask it again in this run."""


class RobotsDisallowed(SourceBlocked):
    """robots.txt excludes this page. Other pages of the site may be allowed."""


class FetchError(Exception):
    """A temporary or unexpected failure after all retries."""


class RefusedAddress(Exception):
    """The host is not on the public internet."""


def resolve_host(host: str) -> list[str]:
    return list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)))


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


class GuardTransport(httpx.BaseTransport):
    """Refuses hosts with a non-public address and connects to the address that was checked, so a second
    DNS answer cannot redirect the connection. `local=True` requests (the configured Ollama URL) are exempt."""

    def __init__(self, inner: httpx.BaseTransport, resolver: Callable[[str], Iterable[str]], pin: bool):
        self.inner = inner
        self.resolver = resolver
        self.pin = pin

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.extensions.get("umamap_local"):
            return self.inner.handle_request(request)
        host = request.url.host
        try:
            addresses = list(self.resolver(host))
        except (OSError, UnicodeError) as exc:
            raise httpx.ConnectError(f"cannot resolve {host}", request=request) from exc
        if not addresses or not all(is_public(a) for a in addresses):
            raise RefusedAddress(host)
        if self.pin:
            request.extensions = {**request.extensions, "sni_hostname": host}
            request.url = request.url.copy_with(host=addresses[0])  # the Host header is already set
        return self.inner.handle_request(request)

    def close(self) -> None:
        self.inner.close()


class Http:
    def __init__(
        self,
        min_interval: float = 1.0,
        retries: int = 3,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        resolver: Callable[[str], Iterable[str]] = resolve_host,
    ):
        self.min_interval = min_interval
        self.retries = retries
        self.sleep = sleep
        self._last: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser] = {}
        # Connections are pooled by address, and two sites can share one. Never reuse them.
        direct = httpx.HTTPTransport(limits=httpx.Limits(max_keepalive_connections=0))
        guard = GuardTransport(transport or direct, resolver, pin=transport is None)
        self._client = httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=30, transport=guard, follow_redirects=False
        )

    def request(
        self,
        method: str,
        url: str,
        *,
        blocks: frozenset[int] = BLOCK_STATUSES,
        max_bytes: int | None = None,
        local: bool = False,
        **kwargs,
    ) -> httpx.Response:
        """One request with retries. Redirects are returned, not followed."""
        parts = urlsplit(url)
        host = parts.netloc
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise FetchError("unsupported URL")
        if local:
            kwargs["extensions"] = {"umamap_local": True}
        error = "no attempt made"
        for attempt in range(self.retries + 1):
            if attempt:
                self.sleep(2.0**attempt)
            wait = self._last.get(host, float("-inf")) + self.min_interval - time.monotonic()
            if wait > 0:
                self.sleep(wait)
            try:
                with self._client.stream(method, url, **kwargs) as answer:
                    if answer.status_code in blocks:
                        raise SourceBlocked(f"{host} answered {answer.status_code}")
                    if answer.status_code >= 500:
                        error = f"status {answer.status_code}"
                        continue
                    return self._read(answer, host, MAX_BYTES if max_bytes is None else max_bytes)
            except RefusedAddress:
                raise FetchError(f"{host} is not a public address") from None
            except (httpx.TransportError, httpx.DecodingError) as exc:
                error = type(exc).__name__
                continue
            finally:
                self._last[host] = time.monotonic()
        raise FetchError(f"{host}: {error} after {self.retries + 1} attempts")

    @staticmethod
    def _read(answer: httpx.Response, host: str, limit: int) -> httpx.Response:
        body = bytearray()
        for chunk in answer.iter_bytes(65_536):  # decompressed, so a small zip bomb is caught too
            body += chunk
            if len(body) > limit:
                raise FetchError(f"{host}: response larger than {limit} bytes")
        dropped = ("content-encoding", "content-length", "transfer-encoding")
        headers = [(k, v) for k, v in answer.headers.multi_items() if k.lower() not in dropped]
        return httpx.Response(answer.status_code, headers=headers, content=bytes(body))

    @staticmethod
    def _redirect(url: str, response: httpx.Response) -> str:
        location = response.headers.get("location")
        if not location:
            raise FetchError(f"status {response.status_code} without a redirect target")
        try:
            target = urljoin(url, location)
            httpx.URL(target)
            urlsplit(target).port  # noqa: B018 - raises for a malformed port
        except (ValueError, httpx.InvalidURL) as exc:
            raise FetchError("malformed redirect target") from exc
        return target

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            parser = RobotFileParser()
            target = f"{origin}/robots.txt"
            response = self.get(target)
            for _ in range(MAX_REDIRECTS):
                if not response.is_redirect:
                    break
                target = self._redirect(target, response)
                response = self.get(target)
            if response.is_success:
                parser.parse(response.text.splitlines())
            elif response.status_code in (404, 410):
                parser.parse([])
            else:
                parser.disallow_all = True
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(USER_AGENT, url)

    def get_page(self, url: str) -> httpx.Response:
        """GET a page, checking robots.txt for it and for every redirect target."""
        for _ in range(MAX_REDIRECTS + 1):
            host = urlsplit(url).netloc
            if not self.allowed(url):
                raise RobotsDisallowed(f"robots.txt of {host} disallows this page")
            response = self.get(url)
            if not response.is_redirect:
                if not response.is_success:
                    raise FetchError(f"{host}: status {response.status_code}")
                return response
            url = self._redirect(url, response)
        raise FetchError("too many redirects")
