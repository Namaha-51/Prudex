"""Fetch one public web page safely, or return None.

Rules, all enforced here:
* only http/https on ports 80 and 443, no user names in the address;
* the host is resolved once, every address must be public, and the connection goes to that exact
  address, so a site cannot switch to a private one between the check and the request;
* redirects are followed by hand and each hop is checked again;
* robots.txt is respected; when it cannot be read because of a server error, the page is skipped;
* size, time and content type are limited.

What comes back is untrusted text. It is only searched and measured by code, never put in a model prompt.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import ipaddress
import re
import socket
from threading import Lock
import time
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
import urllib3

USER_AGENT = "competitor-check/1.0"
MAX_BYTES = 600_000
MAX_REDIRECTS = 3
MAX_SECONDS = 8.0
TIMEOUT = urllib3.Timeout(connect=3.0, read=5.0)
TEXT_TYPES = ("text/html", "application/xhtml+xml", "text/plain")

_robots: dict[str, RobotFileParser | None] = {}
_robots_lock = Lock()


class FetchRefused(Exception):
    """The address is not allowed, or the page broke a limit."""


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str


def public_ipv4(host: str, port: int) -> str:
    """One public IPv4 address for the host. Refused when any of its addresses is not public."""
    try:
        found = {row[4][0] for row in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)}
    except (OSError, UnicodeError) as error:
        raise FetchRefused("host not found") from error
    for address in found:
        parsed = ipaddress.ip_address(address)
        if not parsed.is_global or parsed.is_multicast or parsed.is_reserved:
            raise FetchRefused("address is not public")
    if not found:
        raise FetchRefused("host has no address")
    return sorted(found)[0]


def _get_once(url: str, deadline: float) -> tuple[int, dict, bytes]:
    """One request to a checked address. No redirects are followed here."""
    try:
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as error:
        raise FetchRefused("bad address") from error
    host = (parts.hostname or "").rstrip(".")
    if parts.scheme not in ("http", "https") or not host or parts.username or parts.password or port not in (80, 443):
        raise FetchRefused("address not allowed")
    address = public_ipv4(host, port)
    if parts.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(address, port, server_hostname=host, assert_hostname=host,
                                           cert_reqs="CERT_REQUIRED", ca_certs=requests.certs.where())
    else:
        pool = urllib3.HTTPConnectionPool(address, port)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        response = pool.request("GET", path, headers={"Host": host, "User-Agent": USER_AGENT, "Accept": "text/html,text/plain"},
                                redirect=False, retries=False, timeout=TIMEOUT, preload_content=False)
        try:
            body = b""
            while len(body) < MAX_BYTES:
                if time.monotonic() > deadline:
                    raise FetchRefused("too slow")
                chunk = response.read(32_768, decode_content=True)
                if not chunk:
                    break
                body += chunk
            return response.status, {key.lower(): value for key, value in response.headers.items()}, body[:MAX_BYTES]
        finally:
            response.close()
    except (urllib3.exceptions.HTTPError, OSError) as error:
        raise FetchRefused(type(error).__name__) from error
    finally:
        pool.close()


def _get(url: str, deadline: float, *, check_robots: bool) -> tuple[str, int, dict, bytes]:
    for _ in range(MAX_REDIRECTS + 1):
        if check_robots and not robots_allow(url, deadline):
            raise FetchRefused("robots.txt says no")
        status, headers, body = _get_once(url, deadline)
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            url = urljoin(url, headers["location"])
            continue
        return url, status, headers, body
    raise FetchRefused("too many redirects")


def robots_allow(url: str, deadline: float) -> bool:
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}".lower()
    with _robots_lock:
        known = origin in _robots
        rules = _robots.get(origin)
    if not known:
        rules = RobotFileParser()
        try:
            _, status, _, body = _get(f"{origin}/robots.txt", deadline, check_robots=False)
            if status >= 500:
                rules = None
            else:  # a missing robots.txt (4xx) means no rules
                rules.parse(body.decode("utf-8", "replace").splitlines() if status < 400 else [])
        except FetchRefused:
            rules = None
        with _robots_lock:
            _robots[origin] = rules
    return rules is not None and rules.can_fetch(USER_AGENT, url)


class _TextParser(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "iframe"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title: list[str] = []
        self.parts: list[str] = []
        self.skipping = 0
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag == "title":
            self.in_title = True
        elif tag == "meta":
            values = {key: value or "" for key, value in attrs}
            if (values.get("name") or values.get("property") or "").lower() in ("description", "og:description"):
                self.parts.append(values.get("content", ""))

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.skipping:
            return
        (self.title if self.in_title else self.parts).append(data)


def squeeze(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def fetch_page(url: str) -> Page | None:
    """The page's title and visible text, or None for any reason it could not or should not be read."""
    try:
        final_url, status, headers, body = _get(url, time.monotonic() + MAX_SECONDS, check_robots=True)
        kind = headers.get("content-type", "").split(";")[0].strip().lower()
        if status != 200 or kind not in TEXT_TYPES:
            return None
        charset = re.search(r"charset=([\w-]+)", headers.get("content-type", ""))
        try:
            raw = body.decode(charset.group(1) if charset else "utf-8", "replace")
        except LookupError:
            raw = body.decode("utf-8", "replace")
        if kind == "text/plain":
            return Page(final_url, "", squeeze(raw))
        parser = _TextParser()
        parser.feed(raw)
        return Page(final_url, squeeze(" ".join(parser.title))[:300], squeeze(" ".join(parser.parts)))
    except (FetchRefused, ValueError, AssertionError):
        return None
