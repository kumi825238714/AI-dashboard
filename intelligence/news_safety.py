"""Bounded public reading; HTTP is reserved for the Ministry of Education host."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from urllib import request
from urllib.parse import urlencode, urljoin, urlsplit

MAX_BYTES = 2 * 1024 * 1024
HTTP_OFFICIAL_HOSTS = frozenset({"www.moe.gov.cn"})
TIMEOUT = 12
CHALLENGE = re.compile(r"安全验证码|人机验证|人机校验|wappass\.baidu\.com|captcha|cf-chl-|verify you are human|just a moment\.\.\.", re.I)


class Blocked(ValueError):
    def __init__(self, message, response=None):
        super().__init__(message)
        self.response = response


def challenge(payload):
    if isinstance(payload, str) and CHALLENGE.search(payload):
        raise Blocked("网站访问受限（验证码 / 人机验证），已停止读取，请在浏览器直接查看", payload)


def public_url(value):
    from .articles import canonical
    if not isinstance(value, str) or len(value) > 4096 or re.search(r"[\x00-\x20\x7f\\]", value):
        raise ValueError("请输入有效的公开 HTTPS 新闻链接")
    value = canonical(value)
    host = urlsplit(value).hostname
    if "." not in host or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
        raise ValueError("不允许读取本机或内部地址")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not addr.is_global:
            raise ValueError("不允许读取本机或内部地址")
    if "wappass.baidu.com" == host:
        raise Blocked("目标为百度安全验证页，已停止读取，请在浏览器直接查看")
    return value


def fetch_public(value):
    """Article/import reads keep the smaller limit, including official articles."""
    return _fetch(value, MAX_BYTES)


def fetch_feed(value):
    """Official feeds may include large GitHub release bodies; keep their 8 MiB contract."""
    from .webintel import MAX_BYTES as feed_limit
    return _fetch(value, feed_limit)


def _fetch(value, max_bytes):
    """Validate each redirect and resolved address; never retry a challenge."""
    deadline = time.monotonic() + TIMEOUT
    value = public_url(value)
    for _ in range(4):
        parts = urlsplit(value)
        secure = parts.scheme == "https"
        port = 443 if secure else 80
        addresses = socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
        proxy_url = request.getproxies().get(parts.scheme)
        proxy = urlsplit(proxy_url) if proxy_url else None
        # Some configured local proxies use the reserved benchmark range as a
        # synthetic DNS map. Resolve through authenticated HTTPS DNS in that
        # environment, then CONNECT to the validated public IP, never the map.
        fake_net = ipaddress.ip_network("198.18.0.0/15")
        if proxy and addresses and all(ipaddress.ip_address(a[4][0]) in fake_net for a in addresses):
            dns_url = "https://dns.google/resolve?" + urlencode(dict(name=parts.hostname, type="A"))
            with request.urlopen(dns_url, timeout=max(.1, deadline-time.monotonic())) as response:
                raw_dns = response.read(65537)
                if len(raw_dns) > 65536:
                    raise ValueError("DNS 响应超限")
                answer = json.loads(raw_dns)
            addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a["data"], port))
                         for a in answer.get("Answer", []) if a.get("type") == 1]
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError("新闻链接指向非公开网络，已停止读取")
        if time.monotonic() >= deadline:
            raise TimeoutError("读取公开页面超时")
        # Bypass HTTPConnection DNS resolution to prevent DNS rebinding.
        connection_type = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        conn = connection_type(parts.hostname, port, timeout=max(.1, deadline-time.monotonic()))
        raw = None
        tunnel = None
        try:
            if proxy:
                if proxy.scheme != "http" or proxy.username or proxy.password:
                    raise ValueError("当前 HTTPS 出口代理不支持安全隧道读取")
                tunnel = http.client.HTTPConnection(proxy.hostname, proxy.port or 80, timeout=max(.1, deadline-time.monotonic()))
                from .webintel import SOURCES
                # A configured proxy may route first-party domestic hosts by
                # name. Only the immutable feed allowlist uses that route;
                # user-supplied hosts remain pinned to validated public IPs.
                trusted = {urlsplit(s["url"]).hostname for s in SOURCES.values()}
                tunnel.set_tunnel(parts.hostname if parts.hostname in trusted else addresses[0][4][0], port)
                tunnel.connect()
                raw = tunnel.sock
            else:
                raw = socket.socket(addresses[0][0], socket.SOCK_STREAM)
                raw.settimeout(max(.1, deadline-time.monotonic()))
                raw.connect(addresses[0][4])
            transport = ssl.create_default_context().wrap_socket(raw, server_hostname=parts.hostname) if secure else raw
            conn.sock = transport
            conn.request("GET", parts.path + ("?" + parts.query if parts.query else ""),
                         headers={"User-Agent":"EduIntel/1.0", "Accept":"text/html,application/rss+xml,application/xml,application/json", "Accept-Encoding":"identity"})
            res = conn.getresponse()
            if res.status in (401, 403, 429):
                raise Blocked(f"网站 HTTP {res.status}，已停止读取，请在浏览器直接查看",
                              {"status":res.status, "url":value})
            if res.status in (301, 302, 303, 307, 308):
                value = public_url(urljoin(value, res.getheader("Location", "")))
                continue
            if res.status != 200:
                raise ValueError(f"网站 HTTP {res.status}")
            if int(res.getheader("Content-Length", "0")) > max_bytes:
                raise ValueError(f"页面超过 {max_bytes // (1024 * 1024)} MiB 读取限额")
            chunks, size = [], 0
            while True:
                transport.settimeout(max(.1, deadline-time.monotonic()))
                chunk = res.read1(min(65536, max_bytes + 1 - size))
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"页面超过 {max_bytes // (1024 * 1024)} MiB 读取限额")
                if time.monotonic() >= deadline:
                    raise TimeoutError("读取公开页面超时")
            data = b"".join(chunks)
            charset = res.headers.get_content_charset()
            if not charset:
                detected = re.search(br'charset\s*=\s*["\x27]?([\w-]+)', data[:8192], re.I)
                charset = detected[1].decode("ascii") if detected else "utf-8-sig"
            try:
                payload = data.decode(charset, errors="replace")
            except LookupError:
                payload = data.decode("utf-8", errors="replace")
            challenge(payload)
            return payload
        finally:
            conn.close()
            if raw:
                raw.close()
            if tunnel:
                tunnel.close()
    raise ValueError("页面重定向次数超限")
