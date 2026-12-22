"""Fetch a public http(s) URL and extract readable text."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

# Local fetch limits. They keep a single URL from hanging the worker or
# filling disk with a huge download. Raising them helps large articles and
# increases SSRF/DoS exposure on this unauthenticated local app.
_FETCH_TIMEOUT_SECONDS = 15.0
_MAX_RESPONSE_BYTES = 2_000_000
_MAX_REDIRECTS = 5
_ALLOWED_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml", "text/plain"})
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class UrlFetchError(Exception):
    """Readable fetch or extraction failure stored on the item."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class FetchedPage:
    text: str
    title: str | None


async def fetch_url_text(url: str) -> FetchedPage:
    current_url = url
    timeout = httpx.Timeout(_FETCH_TIMEOUT_SECONDS)
    headers = {"User-Agent": "AI-Knowledge-Inbox/1.0"}

    async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=False) as client:
        for _ in range(_MAX_REDIRECTS + 1):
            await _assert_public_http_url(current_url)
            try:
                async with client.stream("GET", current_url) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise UrlFetchError(
                                "The URL redirected without a Location header. Try a direct page URL."
                            )
                        current_url = urljoin(str(response.url), location)
                        continue

                    if response.status_code >= 400:
                        raise UrlFetchError(
                            f"The URL returned HTTP {response.status_code}. "
                            "Check that the page is public and try again."
                        )

                    content_type = _normalise_content_type(response.headers.get("content-type"))
                    if content_type not in _ALLOWED_CONTENT_TYPES:
                        raise UrlFetchError(
                            "The URL did not return HTML or plain text. "
                            "Save the page as a note, or use a different URL."
                        )

                    body = await _read_limited_body(response)
            except UrlFetchError:
                raise
            except httpx.TimeoutException as exc:
                raise UrlFetchError(
                    "Fetching the URL timed out. Retry, or save the page as a note."
                ) from exc
            except httpx.RequestError as exc:
                raise UrlFetchError(
                    "The URL could not be fetched. Check the address and your network, then retry."
                ) from exc

            decoded = _decode_body(body, response.encoding)
            if content_type == "text/plain":
                text = decoded.strip()
                title = None
            else:
                text, title = await asyncio.to_thread(_extract_html, decoded)

            if not text:
                raise UrlFetchError(
                    "No readable text was extracted. The page may be JavaScript-only; "
                    "save the content as a note instead."
                )
            return FetchedPage(text=text, title=title)

    raise UrlFetchError(
        f"The URL redirected more than {_MAX_REDIRECTS} times. Try a direct page URL."
    )


async def _assert_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UrlFetchError("Only public http and https URLs can be fetched.")

    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise UrlFetchError(
            "Localhost URLs are blocked. Use a public http or https address."
        )

    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None
    if literal_ip is not None:
        _reject_blocked_ip(literal_ip)
        return

    try:
        # DNS resolution is blocking; keep it off the event loop.
        address_info = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise UrlFetchError(
            "The URL hostname could not be resolved. Check the address and retry."
        ) from exc

    if not address_info:
        raise UrlFetchError(
            "The URL hostname could not be resolved. Check the address and retry."
        )

    for info in address_info:
        _reject_blocked_ip(ipaddress.ip_address(info[4][0]))


def _reject_blocked_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    # Check every resolved address, including redirect targets, so a public
    # hostname cannot bounce the fetcher onto a private or link-local host.
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
    ):
        raise UrlFetchError(
            "The URL resolves to a blocked local or private address. "
            "Use a public http or https page."
        )


async def _read_limited_body(response: httpx.Response) -> bytes:
    chunks: list[bytes] = []
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > _MAX_RESPONSE_BYTES:
            raise UrlFetchError(
                f"The URL response exceeded {_MAX_RESPONSE_BYTES} bytes. "
                "Save a shorter excerpt as a note instead."
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _normalise_content_type(header_value: str | None) -> str:
    if not header_value:
        return ""
    return header_value.split(";", 1)[0].strip().lower()


def _decode_body(body: bytes, encoding: str | None) -> str:
    charset = encoding or "utf-8"
    try:
        return body.decode(charset)
    except (LookupError, UnicodeDecodeError):
        return body.decode("utf-8", errors="replace")


def _extract_html(html: str) -> tuple[str, str | None]:
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    metadata = trafilatura.extract_metadata(html)
    title = metadata.title.strip() if metadata and metadata.title else None
    return text.strip(), title
