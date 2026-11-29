"""Polite, bounded HTTPS retrieval; no login, cookies, proxies or bypasses."""
import ipaddress
import re
import socket
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

USER_AGENT = "ArteonWatch/1.0 (+https://github.com/cristian1tamu/arteon-watch)"
MAX_BYTES = 8_000_000


class FetchError(Exception):
    def __init__(self, reason, status=None):
        super().__init__(reason)
        self.status = status


@dataclass
class Response:
    url: str
    body: str
    status: int = 200


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def public_url(url):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.port not in (None, 443):
        raise FetchError("Only public HTTPS URLs on port 443 are allowed")
    try:
        addresses = socket.getaddrinfo(p.hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise FetchError("DNS lookup failed") from exc
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise FetchError("Non-public destination rejected")
    return p


def robots_policy(text, url, agent="arteonwatch"):
    """RFC-style longest matching allow/disallow, including * and terminal $."""
    groups, agents, rules, delay = [], [], [], 1.0
    started = False
    for raw in text.splitlines() + ["User-agent: __end__"]:
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (x.strip() for x in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if started:
                groups.append((agents, rules, delay))
                agents, rules, delay, started = [], [], 1.0, False
            agents.append(value.lower())
        elif agents and key in ("allow", "disallow", "crawl-delay"):
            started = True
            if key == "crawl-delay":
                try:
                    delay = max(1.0, float(value))
                except ValueError:
                    pass
            elif value:
                rules.append((key == "allow", value))
    specific = [g for g in groups if any(a != "*" and a in agent for a in g[0])]
    selected = specific or [g for g in groups if "*" in g[0]]
    target = urlsplit(url).path or "/"
    if urlsplit(url).query:
        target += "?" + urlsplit(url).query
    matches = []
    for _, group_rules, _ in selected:
        for allow, pattern in group_rules:
            end = pattern.endswith("$")
            pattern = pattern[:-1] if end else pattern
            regex = "^" + ".*".join(re.escape(p) for p in pattern.split("*")) + ("$" if end else "")
            if re.search(regex, target):
                matches.append((len(pattern.replace("*", "")), allow))
    return (max(matches)[1] if matches else True, max([g[2] for g in selected] or [1.0]))


class Client:
    def __init__(self):
        self.opener = build_opener(NoRedirect())
        self.robots = {}
        self.last = {}
        self.cache = {}

    def _raw(self, url, delay=1.0):
        host = public_url(url).hostname
        time.sleep(max(0, self.last.get(host, 0) + delay - time.monotonic()))
        self.last[host] = time.monotonic()
        try:
            with self.opener.open(Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xml,text/plain"}), timeout=25) as r:
                body = r.read(MAX_BYTES + 1)
                if len(body) > MAX_BYTES:
                    raise FetchError("Response exceeds size limit")
                return Response(url, body.decode("utf-8", errors="replace"))
        except HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                return Response(urljoin(url, exc.headers.get("Location", "")), "", exc.code)
            raise FetchError(f"HTTP {exc.code}", exc.code) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise FetchError("Network or TLS retrieval failed") from exc

    def get(self, url, redirects=0):
        if url in self.cache:
            return self.cache[url]
        if redirects > 4:
            raise FetchError("Too many redirects")
        p = public_url(url)
        origin = f"https://{p.netloc}"
        if origin not in self.robots:
            try:
                r = self._raw(origin + "/robots.txt")
                # A redirect/error cannot be interpreted as permission.
                if r.status != 200 or "<html" in r.body[:500].lower():
                    raise FetchError("robots.txt unavailable or not plain text")
                self.robots[origin] = r.body
            except FetchError as exc:
                if exc.status == 404:
                    self.robots[origin] = ""
                else:
                    raise FetchError(f"robots.txt could not be verified: {exc}") from exc
        allowed, delay = robots_policy(self.robots[origin], url)
        if not allowed:
            raise FetchError("Blocked by robots.txt")
        r = self._raw(url, delay)
        if r.status != 200:
            # Check the destination's robots before following any redirect.
            r = self.get(r.url, redirects + 1)
        if re.search(r"<title>\s*(access denied|just a moment|robot|captcha)", r.body, re.I):
            raise FetchError("Access challenge; no bypass attempted")
        self.cache[url] = r
        return r
