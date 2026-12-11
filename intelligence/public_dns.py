"""Validate public destinations, including translated DNS answers from local TUNs."""
import http.client
import ipaddress
import json
import socket
import ssl
import time
from urllib import request
from urllib.parse import urlencode, urlsplit

_FAKE = ipaddress.ip_network("198.18.0.0/15")
_TRANSLATED = ipaddress.ip_network("::ffff:0:0:0/96")


def normalized(value):
    ip = ipaddress.ip_address(value)
    if ip.version == 6:
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip in _TRANSLATED:
            return ipaddress.IPv4Address(int(ip) & 0xffffffff)
    return ip


def public(ip):
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and not getattr(ip, "is_site_local", False)


def outbound_proxy(scheme):
    value = request.getproxies().get(scheme)
    if not value:
        return None
    proxy = urlsplit(value)
    if proxy.scheme != "http" or not proxy.hostname or proxy.username or proxy.password:
        raise ValueError("当前出口代理不支持安全隧道读取")
    return proxy


def connect_proxy(proxy, ip, port, timeout):
    tunnel = http.client.HTTPConnection(proxy.hostname, proxy.port or 80, timeout=timeout)
    tunnel.set_tunnel(f"[{ip}]" if ":" in ip else ip, port)
    try:
        tunnel.connect()
        return tunnel.sock
    except BaseException:
        tunnel.close()
        raise


def _resolve(host, deadline):
    for endpoint in ("223.5.5.5", "8.8.8.8"):
        answers = []
        try:
            for kind in ("A", "AAAA"):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("公开 DNS 核验超时")
                timeout = min(3, remaining)
                conn = http.client.HTTPSConnection(endpoint, timeout=timeout)
                proxy = outbound_proxy("https")
                try:
                    if proxy:
                        raw = connect_proxy(proxy, endpoint, 443, timeout)
                        try:
                            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=endpoint)
                        finally:
                            raw.close()
                    conn.request("GET", "/resolve?" + urlencode(dict(name=host, type=kind)),
                                 headers={"Accept": "application/dns-json"})
                    response = conn.getresponse()
                    payload = response.read(65537)
                    if len(payload) > 65536 or response.status != 200:
                        raise OSError("公开 DNS 服务不可用")
                    result = json.loads(payload)
                    if result.get("Status") != 0 or result.get("TC"):
                        raise OSError("公开 DNS 响应不完整")
                    for row in result.get("Answer", []):
                        if row["type"] in (1, 28):
                            ip = normalized(row["data"])
                            if not public(ip):
                                raise ValueError("来源地址解析到非公开网络")
                            answers.append(ip)
                finally:
                    conn.close()
        except (OSError, http.client.HTTPException, json.JSONDecodeError):
            continue
        if answers:
            return answers
    raise ValueError("公开 DNS 核验未完成")


def addresses(host, port, *, local=False, timeout=10):
    ips = [normalized(row[4][0]) for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not local and any(ip in _FAKE for ip in ips):
        if any(ip not in _FAKE and not public(ip) for ip in ips):
            raise ValueError("来源地址解析到非公开网络")
        ips = _resolve(host, time.monotonic() + timeout)
    if not ips or any(not (ip.is_loopback if local else public(ip)) for ip in ips):
        raise ValueError("来源地址解析到非公开网络")
    return list(dict.fromkeys(str(ip) for ip in ips))
