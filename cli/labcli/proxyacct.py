"""Proxy accounts (Trojan, VLESS, VMess, Shadowsocks, Hysteria2) from links, Clash YAML, or a subscription -> clean fields for mihomo. Pure, no network except
resolve() (DNS).

The input is NOT trusted. Every account is rebuilt from a list of allowed fields; unknown fields are dropped (dialer-proxy, interface-name, routing-mark, smux,
certificate file paths, ...). A known field with a wrong form gets the account rejected; nothing is guessed.
Errors carry only a code (SKIP_TEXT), never a value: links, passwords, UUIDs, and addresses are secrets.
"""

import base64
import binascii
import hashlib
import hmac
import ipaddress
import json
import queue
import re
import socket
import threading
import time
import unicodedata
from urllib.parse import unquote

from labcli import clashyaml

TYPES = ("trojan", "vless", "vmess", "ss", "hysteria2")
TYPE_LABEL = {"trojan": "Trojan", "vless": "VLESS", "vmess": "VMess", "ss": "Shadowsocks", "hysteria2": "Hysteria2"}
MAX_SERVERS = 600
NAME_MAX = 48
RESOLVE_S = 12

# Reasons for skipping an account. The panel translates them through the error catalog (err.px.skip_<code>).
SKIP_TEXT = {
    "type": "jenis akun atau transportnya belum didukung",
    "field": "isian akun tidak lengkap atau tidak valid",
    "pin": "sidik jari sertifikat harus SHA-256 (64 angka heksadesimal)",
    "host": "alamat server akun ini tidak valid",
    "loopback": "alamat server menunjuk ke Mac ini sendiri atau alamat khusus",
    "private": "alamat server ada di jaringan pribadi, dan itu hanya boleh untuk akun yang ditempel sendiri",
    "core": "isian akun ditolak mihomo",
    "limit": "melebihi batas 600 server",
}


class Bad(ValueError):
    """One account cannot be used; args[0] = the code in SKIP_TEXT."""


def bad(code):
    return Bad(code)


# ------------------------------------------------------------------ field readers

_TEXT = re.compile(r"[\x21-\x7e]+")
_UUID = re.compile(r"[0-9a-fA-F]{8}-?(?:[0-9a-fA-F]{4}-?){3}[0-9a-fA-F]{12}")
_LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL}){{0,12}}\.?")
_NONE = ("", "~", "null", "Null", "NULL")


def text(v, limit=512, code="field"):
    """A simple value as text that is safe to write into the configuration ("" when it is not filled in)."""
    if v is None or (isinstance(v, clashyaml.Plain) and v in _NONE):
        return ""
    if isinstance(v, bool) or not isinstance(v, (str, int)):
        raise bad(code)
    s = str(v)
    if len(s) > limit or not s.isprintable():
        raise bad(code)
    return s


def flag(v):
    if isinstance(v, (bool, int)):
        return bool(v)
    return isinstance(v, str) and v.strip().lower() in ("1", "true", "yes", "on")


def number(v, lo, hi, default=None):
    s = text(v, 12)
    if not s and default is not None:
        return default
    if not re.fullmatch(r"[0-9]{1,6}", s) or not lo <= int(s) <= hi:
        raise bad("field")
    return int(s)


def sub(raw, key):
    v = raw.get(key)
    if v is None or (isinstance(v, str) and v in _NONE):
        return {}
    if not isinstance(v, dict):
        raise bad("field")
    return v


def first(v):
    return (v[0] if v else "") if isinstance(v, list) else v


def host_name(h):
    """Server address or TLS name in canonical form; refuses unusual ways to write an IP (127.1, 0x7f000001, 2130706433)."""
    h = text(h, 253, "host").strip("[]")
    try:
        return str(ipaddress.ip_address(h))
    except ValueError:
        pass
    if not h.isascii():
        try:
            h = h.encode("idna").decode()
        except UnicodeError:
            raise bad("host") from None
    if not _HOST.fullmatch(h) or re.fullmatch(r"[0-9]+|0[xX][0-9a-fA-F]*", h.rstrip(".").split(".")[-1]):
        raise bad("host")
    return h.rstrip(".").lower()


def pin(v):
    """Certificate fingerprint: 64 hex digits (colons allowed). Any other form is refused, so that a pin is never silently ignored."""
    s = text(v, 128, "pin").replace(":", "").strip()
    if s and not re.fullmatch(r"[0-9a-fA-F]{64}", s):
        raise bad("pin")
    return s.lower()


# ------------------------------------------------------------------ allowed fields

UTLS = ("chrome", "firefox", "safari", "ios", "android", "edge", "360", "qq", "random", "randomized")
SS_CIPHERS = (
    "aes-128-gcm", "aes-192-gcm", "aes-256-gcm", "chacha20-ietf-poly1305", "xchacha20-ietf-poly1305",
    "2022-blake3-aes-128-gcm", "2022-blake3-aes-256-gcm", "2022-blake3-chacha20-poly1305",
    "aes-128-ctr", "aes-192-ctr", "aes-256-ctr", "aes-128-cfb", "aes-192-cfb", "aes-256-cfb", "chacha20-ietf", "xchacha20", "rc4-md5",
)  # fmt: skip
SS_ALIAS = {
    "chacha20-poly1305": "chacha20-ietf-poly1305",
    "xchacha20-poly1305": "xchacha20-ietf-poly1305",
    "aead_aes_128_gcm": "aes-128-gcm",
    "aead_aes_256_gcm": "aes-256-gcm",
    "aead_chacha20_poly1305": "chacha20-ietf-poly1305",
}


def _tls(raw, out, sni_key):
    """The shared TLS fields. Returns True when the account asks to skip the certificate check and no pin takes its place."""
    sni = text(raw.get(sni_key) or raw.get("sni") or raw.get("servername"), 253)
    if sni:
        out[sni_key] = host_name(sni)
    alpn = raw.get("alpn")
    if alpn:
        items = [text(x, 20) for x in (alpn if isinstance(alpn, list) else str(alpn).split(","))][:6]
        items = [x.strip() for x in items if x.strip()]
        if any(not re.fullmatch(r"[A-Za-z0-9./-]{1,20}", x) for x in items):
            raise bad("field")
        if items:
            out["alpn"] = items
    fp = pin(raw.get("fingerprint"))
    if fp:
        out["fingerprint"] = fp
    client = text(raw.get("client-fingerprint"), 32).lower()
    if client and client != "none":
        out["client-fingerprint"] = client if client in UTLS else "chrome"
    return flag(raw.get("skip-cert-verify")) and not fp


def _reality(raw, out):
    r = sub(raw, "reality-opts")
    if not r:
        return False
    key, sid = text(r.get("public-key"), 64), text(r.get("short-id"), 32)
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", key) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}){0,8}", sid):
        raise bad("field")
    out["reality-opts"] = {"public-key": key, **({"short-id": sid} if sid else {})}
    out.setdefault("client-fingerprint", "chrome")  # Reality needs uTLS
    return True


def _path(v):
    p = text(first(v), 1024)
    return p if p.startswith("/") else "/" + p


def _header_host(o):
    h = o.get("headers")
    v = h.get("Host", h.get("host")) if isinstance(h, dict) else None
    v = text(first(v), 260)
    if v and not re.fullmatch(r"[A-Za-z0-9._:\[\]-]+", v):
        raise bad("field")
    return v


def _network(raw, out, allowed):
    """Transport. Unknown kinds are refused: without the right transport the account would never connect."""
    net = text(raw.get("network"), 16).lower() or "tcp"
    ws = sub(raw, "ws-opts")
    if net == "httpupgrade":
        net, ws = "ws", {**ws, "v2ray-http-upgrade": True}
    if net in ("tcp", "raw"):
        return "tcp"
    if net not in allowed:
        raise bad("type")
    out["network"] = net
    if net == "ws":
        path, host = _path(ws.get("path", raw.get("ws-path"))), _header_host(ws) or _header_host({"headers": raw.get("ws-headers")})
        o = {"path": path}
        m = re.search(r"[?&]ed=([0-9]{1,5})$", path)
        if m:
            o = {"path": path[: m.start()] or "/", "max-early-data": min(int(m[1]), 65535), "early-data-header-name": "Sec-WebSocket-Protocol"}
        elif ws.get("max-early-data"):
            name = text(ws.get("early-data-header-name"), 64) or "Sec-WebSocket-Protocol"
            if not re.fullmatch(r"[A-Za-z0-9-]+", name):
                raise bad("field")
            o |= {"max-early-data": number(ws["max-early-data"], 0, 65535), "early-data-header-name": name}
        if host:
            o["headers"] = {"Host": host}
        if flag(ws.get("v2ray-http-upgrade")):
            o["v2ray-http-upgrade"] = True
            if flag(ws.get("v2ray-http-upgrade-fast-open")):
                o["v2ray-http-upgrade-fast-open"] = True
        out["ws-opts"] = o
    elif net == "grpc":
        out["grpc-opts"] = {"grpc-service-name": text(sub(raw, "grpc-opts").get("grpc-service-name"), 512)}
    elif net == "h2":
        o = sub(raw, "h2-opts")
        hosts = [host_name(h) for h in (o.get("host") if isinstance(o.get("host"), list) else [o.get("host")]) if h][:8]
        out["h2-opts"] = {"path": _path(o.get("path")), **({"host": hosts} if hosts else {})}
    elif net == "http":
        o = sub(raw, "http-opts")
        host = _header_host(o)
        out["http-opts"] = {"method": "GET", "path": [_path(o.get("path"))], **({"headers": {"Host": [host]}} if host else {})}
    elif net == "xhttp":
        o = sub(raw, "xhttp-opts")
        mode, host = text(o.get("mode"), 16) or "auto", text(o.get("host"), 253)
        if mode not in ("auto", "stream-one", "stream-up", "packet-up"):
            raise bad("type")
        out["xhttp-opts"] = {"path": _path(o.get("path")), "mode": mode, **({"host": host_name(host)} if host else {})}
    return net


def _uuid(v):
    u = text(v, 64)
    if not _UUID.fullmatch(u) and not re.fullmatch(r"[\x21-\x7e]{1,30}", u):
        raise bad("field")
    return u


def _trojan(raw, out):
    out["password"] = text(raw.get("password"), 256)
    if not out["password"]:
        raise bad("field")
    insecure = _tls(raw, out, "sni")
    reality = _reality(raw, out)
    _network(raw, out, ("ws", "grpc"))
    ss = sub(raw, "ss-opts")
    if flag(ss.get("enabled")):
        m = text(ss.get("method"), 32).lower()
        if m not in ("aes-128-gcm", "aes-256-gcm", "chacha20-ietf-poly1305"):
            raise bad("type")
        out["ss-opts"] = {"enabled": True, "method": m, "password": text(ss.get("password"), 256)}
    return insecure and not reality


def _vless(raw, out):
    out["uuid"] = _uuid(raw.get("uuid"))
    tls = flag(raw.get("tls"))
    insecure = reality = False
    if tls:
        out["tls"] = True
        insecure = _tls(raw, out, "servername")
        reality = _reality(raw, out)
    net = _network(raw, out, ("ws", "grpc", "h2", "http", "xhttp"))
    flow = text(raw.get("flow"), 40).removesuffix("-udp443")
    if flow:
        if flow != "xtls-rprx-vision" or not tls or net != "tcp":
            raise bad("type")
        out["flow"] = flow
    enc = text(raw.get("encryption"), 4096)
    if enc and enc != "none":
        if not re.fullmatch(r"[A-Za-z0-9._-]+", enc):
            raise bad("field")
        out["encryption"] = enc
    return insecure and not reality


def _vmess(raw, out):
    out["uuid"] = _uuid(raw.get("uuid"))
    out["alterId"] = number(raw.get("alterId"), 0, 65535, 0)
    c = text(raw.get("cipher"), 32).lower() or "auto"
    if c not in ("auto", "none", "zero", "aes-128-gcm", "chacha20-poly1305"):
        raise bad("type")
    out["cipher"] = c
    insecure = False
    if flag(raw.get("tls")):
        out["tls"] = True
        insecure = _tls(raw, out, "servername")
        if _reality(raw, out):
            insecure = False
    for k in ("global-padding", "authenticated-length"):
        if flag(raw.get(k)):
            out[k] = True
    _network(raw, out, ("ws", "grpc", "h2", "http"))
    return insecure


def _ss(raw, out):
    c = text(raw.get("cipher"), 40).lower()
    c = SS_ALIAS.get(c, c)
    if c not in SS_CIPHERS:
        raise bad("type")
    out |= {"cipher": c, "password": text(raw.get("password"), 512)}
    if not out["password"]:
        raise bad("field")
    if flag(raw.get("udp-over-tcp")):
        out["udp-over-tcp"] = True
    plugin = text(raw.get("plugin"), 32).lower()
    if not plugin:
        return False
    o = sub(raw, "plugin-opts")
    host = text(o.get("host"), 253)
    if plugin in ("obfs", "obfs-local", "simple-obfs"):
        mode = text(o.get("mode"), 16)
        if mode not in ("http", "tls"):
            raise bad("type")
        out |= {"plugin": "obfs", "plugin-opts": {"mode": mode, "host": host_name(host) if host else "bing.com"}}
        return False
    if plugin == "v2ray-plugin":
        if (text(o.get("mode"), 16) or "websocket") != "websocket":
            raise bad("type")
        p = {"mode": "websocket", "path": _path(o.get("path")), "mux": flag(o.get("mux", True))}
        if host:
            p["host"] = host_name(host)
        fp = pin(o.get("fingerprint"))
        if flag(o.get("tls")):
            p["tls"] = True
            if fp:
                p["fingerprint"] = fp
        out |= {"plugin": plugin, "plugin-opts": p}
        return bool(p.get("tls")) and flag(o.get("skip-cert-verify")) and not fp
    if plugin == "shadow-tls":
        p = {"host": host_name(host), "password": text(o.get("password"), 256), "version": number(o.get("version"), 1, 3, 2)}
        fp = pin(o.get("fingerprint"))
        if fp:
            p["fingerprint"] = fp
        client = text(raw.get("client-fingerprint"), 32).lower()
        out |= {"plugin": plugin, "plugin-opts": p, "client-fingerprint": client if client in UTLS else "chrome"}
        return flag(o.get("skip-cert-verify")) and not fp
    raise bad("type")


def _hysteria2(raw, out):
    out["password"] = text(raw.get("password") or raw.get("auth"), 256)
    insecure = _tls(raw, out, "sni")
    out.pop("client-fingerprint", None)  # QUIC does not use uTLS
    ports = text(raw.get("ports"), 200).replace(" ", "")
    if ports:
        if not re.fullmatch(r"[0-9]{1,5}(?:-[0-9]{1,5})?(?:[,/][0-9]{1,5}(?:-[0-9]{1,5})?){0,20}", ports) or any(not 1 <= int(x) <= 65535 for x in re.findall(r"[0-9]+", ports)):
            raise bad("field")
        out["ports"] = ports
        if raw.get("hop-interval"):
            out["hop-interval"] = number(raw["hop-interval"], 5, 3600)
    obfs = text(raw.get("obfs"), 32).lower()
    if obfs and obfs != "none":
        if obfs != "salamander":
            raise bad("type")
        out |= {"obfs": obfs, "obfs-password": text(raw.get("obfs-password"), 256)}
    for k in ("up", "down"):
        v = text(raw.get(k), 20)
        if v:
            if not re.fullmatch(r"[0-9]{1,6}(?: ?[KMGkmg]?bps)?", v):
                raise bad("field")
            out[k] = v
    return insecure


_CLEAN = {"trojan": _trojan, "vless": _vless, "vmess": _vmess, "ss": _ss, "hysteria2": _hysteria2}


def clean(raw):
    """raw dict -> (fields for mihomo without name, asks_to_skip_verification). skip-cert-verify is NEVER in the result."""
    if not isinstance(raw, dict):
        raise bad("field")
    t = text(raw.get("type"), 20).lower()
    t = {"hy2": "hysteria2", "shadowsocks": "ss"}.get(t, t)
    if t not in _CLEAN:
        raise bad("type")
    server = host_name(raw.get("server"))
    if not server:
        raise bad("host")
    out = {"type": t, "server": server, "port": number(raw.get("port"), 1, 65535, 443 if t == "hysteria2" and raw.get("ports") else None)}
    return out, _CLEAN[t](raw, out)


def is_plain(p):
    """The traffic between the Mac and this server is not encrypted by the protocol itself."""
    if p["type"] == "vless":
        return not p.get("tls") and "encryption" not in p
    return p["type"] == "vmess" and p["cipher"] in ("none", "zero") and not p.get("tls")


# ------------------------------------------------------------------ links


def b64(s):
    s = re.sub(r"\s+", "", s).replace("-", "+").replace("_", "/").rstrip("=")
    if not s or not re.fullmatch(r"[A-Za-z0-9+/]+", s):
        raise bad("field")
    try:
        return base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise bad("field") from None


def _dec(s):
    try:
        return unquote(s, errors="strict")
    except UnicodeDecodeError:
        raise bad("field") from None


def _split(link):
    """(userinfo, host, port, params, name). Without urllib: its error messages can contain parts of the link."""
    body, _, name = link.partition("#")
    body = body.split("://", 1)[1]
    body, _, query = body.partition("?")
    user, _, addr = body.rpartition("@")
    addr = addr.split("/", 1)[0]  # base64 userinfo may contain '/'
    m = re.fullmatch(r"(\[[0-9A-Fa-f:.]+\]|[^:\[\]]+)(?::([0-9,\-]*))?", addr)
    if not m:
        raise bad("field")
    q = {}
    for part in query.split("&"):
        k, _, v = part.partition("=")
        if k:
            q.setdefault(_dec(k), _dec(v))
    return user, m[1], m[2] or "", q, _dec(name)


def _from_query(q, net_default="tcp"):
    """The link parameters shared by Trojan, VLESS, and new-style VMess."""
    net = (q.get("type") or net_default).lower()
    raw = {
        "sni": q.get("sni") or q.get("peer") or "",
        "alpn": q.get("alpn", ""),
        "client-fingerprint": q.get("fp", ""),
        "fingerprint": q.get("pinSHA256") or q.get("pcs") or q.get("fingerprint") or "",
        "skip-cert-verify": any(flag(q.get(k)) for k in ("allowInsecure", "allow_insecure", "insecure", "skip-cert-verify")),
        "flow": q.get("flow", ""),
    }
    host, path = q.get("host", ""), q.get("path", "")
    if net in ("tcp", "raw") and (q.get("headerType") or "none") == "http":
        net = "http"
    raw["network"] = "xhttp" if net == "splithttp" else net
    if net in ("ws", "httpupgrade"):
        raw["ws-opts"] = {"path": path, "headers": {"Host": host}}
    elif net == "grpc":
        raw["grpc-opts"] = {"grpc-service-name": q.get("serviceName", "")}
    elif net == "h2":
        raw["h2-opts"] = {"path": path, "host": [h for h in host.split(",") if h]}
    elif net == "http":
        raw["http-opts"] = {"path": path, "headers": {"Host": host.split(",")[0]}}
    elif net in ("xhttp", "splithttp"):
        raw["xhttp-opts"] = {"path": path, "host": host, "mode": q.get("mode", "")}
    if q.get("security") == "reality" or q.get("pbk"):
        raw["reality-opts"] = {"public-key": q.get("pbk", ""), "short-id": q.get("sid", "")}
    return raw


def _link_trojan(link):
    user, host, port, q, name = _split(link)
    if q.get("security", "tls") not in ("tls", "reality", ""):
        raise bad("type")
    return {"type": "trojan", "name": name, "server": host, "port": port or 443, "password": _dec(user), **_from_query(q)}


def _link_vless(link, kind="vless"):
    user, host, port, q, name = _split(link)
    sec = q.get("security", "")
    if sec not in ("", "none", "tls", "reality"):
        raise bad("type")
    raw = {"type": kind, "name": name, "server": host, "port": port, "uuid": _dec(user), "tls": sec in ("tls", "reality"), **_from_query(q)}
    if sec == "reality" and "reality-opts" not in raw:
        raise bad("field")
    if kind == "vmess":
        return raw | {"cipher": q.get("encryption", "auto"), "alterId": 0}
    return raw | {"encryption": q.get("encryption", "")}


def _link_vmess(link):
    body = link.split("://", 1)[1]
    if "@" in body:
        return _link_vless(link, "vmess")
    try:
        d = json.loads(b64(body.split("#", 1)[0].split("?", 1)[0]))
    except (ValueError, RecursionError):
        raise bad("field") from None
    if not isinstance(d, dict):
        raise bad("field")
    s = lambda k: "" if d.get(k) is None else str(d[k]) if isinstance(d[k], (str, int)) else ""  # noqa: E731
    net = s("net") or "tcp"
    q = {"type": net, "host": s("host"), "path": s("path"), "headerType": s("type"), "sni": s("sni"), "alpn": s("alpn"), "fp": s("fp"), "pcs": s("pcs")}
    if net == "grpc":
        q["serviceName"] = s("path")
    if flag(d.get("allowInsecure")) or flag(d.get("insecure")) or flag(d.get("verify_cert") is False):
        q["allowInsecure"] = "1"
    if s("tls") not in ("", "none", "tls"):
        raise bad("type")
    tls = s("tls") == "tls"
    if tls and not q["sni"] and net in ("ws", "h2"):
        q["sni"] = s("host").split(",")[0]
    return {"type": "vmess", "name": s("ps"), "server": s("add"), "port": s("port"), "uuid": s("id"), "alterId": s("aid") or 0, "cipher": s("scy") or "auto", "tls": tls, **_from_query(q)}


def _link_ss(link):
    body, _, name = link.partition("#")
    if "@" not in body:
        inner = b64(body.split("://", 1)[1].split("?", 1)[0].rstrip("/"))
        user, host, port, q, name = _split_legacy_ss(inner, name)
    else:
        user, host, port, q, name = _split(link)
        user = _dec(user)
        if ":" not in user:
            user = b64(user)
    cipher, sep, pw = user.partition(":")
    if not sep:
        raise bad("field")
    raw = {"type": "ss", "name": name, "server": host, "port": port, "cipher": cipher, "password": pw}
    if q.get("plugin"):
        parts = q["plugin"].split(";")
        o = dict(p.partition("=")[::2] for p in parts[1:] if p)
        raw["plugin"] = parts[0]
        if parts[0] in ("obfs-local", "simple-obfs", "obfs"):
            raw["plugin-opts"] = {"mode": o.get("obfs", o.get("mode", "")), "host": o.get("obfs-host", o.get("host", ""))}
        else:
            raw["plugin-opts"] = {"mode": o.get("mode", "websocket"), "host": o.get("host", ""), "path": o.get("path", ""), "tls": "tls" in o, "mux": o.get("mux", "1") not in ("0", "false")}
    return raw


def _split_legacy_ss(inner, name):
    user, _, addr = inner.rpartition("@")  # the password may contain '@' and '#'
    m = re.fullmatch(r"(\[[0-9A-Fa-f:.]+\]|[^:\[\]]+):([0-9]+)", addr)
    if not m:
        raise bad("field")
    return user, m[1], m[2], {}, _dec(name)


def _link_hy2(link):
    user, host, port, q, name = _split(link)
    raw = {"type": "hysteria2", "name": name, "server": host, "password": _dec(user), "obfs": q.get("obfs", ""), "obfs-password": q.get("obfs-password", ""), **_from_query({**q, "type": "tcp"})}
    ports = q.get("mport") or (port if re.search(r"[,-]", port) else "")
    raw["port"] = re.split(r"[,-]", port)[0] or 443
    if ports:
        raw["ports"] = ports
    return raw


LINKS = {"trojan": _link_trojan, "vless": _link_vless, "vmess": _link_vmess, "ss": _link_ss, "hysteria2": _link_hy2, "hy2": _link_hy2}
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.-]{1,15})://")


def parse_link(link):
    """One link -> a raw dict in Clash style (it still has to go through clean())."""
    m = _SCHEME.match(link)
    if not m or len(link) > 16384:
        raise bad("field")
    f = LINKS.get(m[1].lower())
    if not f:
        raise bad("type")
    return f(link)


# ------------------------------------------------------------------ pasted text or the contents of a subscription


class Unreadable(ValueError):
    """The contents are not a list of accounts; args[0] = the code in UNREADABLE_TEXT."""


UNREADABLE_TEXT = {
    "empty": "tidak ada akun di dalamnya",
    "yaml": "YAML tidak terbaca (baris {line})",
    "html": "yang diterima halaman web, bukan daftar akun; periksa URL langganannya",
    "unknown": "bentuknya tidak dikenali; tempel tautan akun, URL langganan, atau YAML Clash",
}


def subscription_url(s):
    """The URL when the whole text is just one http(s) address; otherwise ""."""
    s = s.strip()
    return s if re.fullmatch(r"https?://[\x21-\x7e]{3,4096}", s, re.I) else ""


def read_accounts(body, nested=False):
    """Text -> a list of raw fields (dict), or Bad for a broken line. Raises Unreadable."""
    s = body.strip("\ufeff \t\r\n")
    if not s:
        raise Unreadable("empty")
    lines = [ln.strip() for ln in s.splitlines() if ln.strip()]
    if any(_SCHEME.match(ln) for ln in lines) and not clashyaml.looks_like(s):
        out = []
        for ln in lines:
            if ln.startswith(("#", "//")):
                continue
            try:
                out.append(parse_link(ln))
            except Bad as e:
                out.append(e)
        return out
    if clashyaml.looks_like(s):
        try:
            got = clashyaml.read_proxies(s)
        except clashyaml.YamlError as e:
            raise Unreadable("yaml", e.line) from None
        if not got:
            raise Unreadable("empty")
        return got
    if re.match(r"<(?:!doctype|html|\?xml|head|body)", s, re.I):
        raise Unreadable("html")
    if not nested:
        try:
            inner = b64(s)
        except Bad:
            raise Unreadable("unknown") from None
        return read_accounts(inner, True)
    raise Unreadable("unknown")


# ------------------------------------------------------------------ display names and masking


def mask_host(h):
    """Enough to tell servers apart, not enough to use them."""
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        parts = h.split(".")
        return "***." + ".".join(parts[-2:]) if len(parts) > 2 else parts[0][:2] + "***" + "".join("." + p for p in parts[1:])
    return ".".join(str(ip).split(".")[:2]) + ".*.*" if ip.version == 4 else ":".join(ip.exploded.split(":")[:2]) + "::*"


def secrets_of(p):
    out = [p.get(k) for k in ("password", "uuid", "obfs-password", "encryption")]
    for k in ("ss-opts", "plugin-opts"):
        out.append((p.get(k) or {}).get("password"))
    out += (p.get("reality-opts") or {}).values()
    return [x for x in out if isinstance(x, str) and x]


# Forms that the panel masks (core.Scrub): if they stayed in, it would cut the JSON of the server list in the middle.
_LOOKS_SECRET = re.compile(r"(?i)(?:pass(?:word)?|token|secret|key)\s*[=:]|bearer\s")


def show_name(name, p):
    """A name from the provider is not trusted: no control or text-direction characters, and it must not contain account secrets or links."""
    try:
        s = text(name if not isinstance(name, str) else "".join(" " if c in "\t\r\n" else c for c in name if not unicodedata.category(c).startswith("C") or c in "\t\r\n"), 4096)
    except Bad:
        s = ""
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()
    low = s.lower()
    if "://" in s or _LOOKS_SECRET.search(s) or p["server"] in low or any(len(x) > 3 and x.lower() in low for x in secrets_of(p)):
        s = ""
    return s[:NAME_MAX].strip() or mask_host(p["server"])


LABEL_MAX = 40


def clean_label(v):
    """A name chosen by the user (connection or server): None when it is empty, too long, has control characters, or looks like a link or a secret."""
    if not isinstance(v, str) or any(unicodedata.category(c).startswith("C") for c in v):
        return None
    s = re.sub(r"\s+", " ", unicodedata.normalize("NFC", v)).strip()
    return s if 0 < len(s) <= LABEL_MAX and "://" not in s and not _LOOKS_SECRET.search(s) else None


def leaks(name, servers):
    """Does the name contain the password, the key, or the address of one of its accounts?"""
    low = name.lower()
    return any(x["proxy"]["server"] in low or any(len(v) > 3 and v.lower() in low for v in secrets_of(x["proxy"])) for x in servers)


_HASH = re.compile(r"(?=[a-f-]*[0-9])(?=[0-9-]*[a-f])[0-9a-f][0-9a-f-]{7,}(?: \([0-9]+\))?", re.I)


def server_name(x, labels=None):
    """The server name to show: the user's choice, then the name from its account. A random or empty name is replaced by the type and the masked address.
    x["name"] itself is not changed because it helps to determine the server key."""
    if labels and x["key"] in labels:
        return labels[x["key"]]
    host = mask_host(x["proxy"]["server"])
    if _HASH.fullmatch(x["name"]) or x["name"].partition(" (")[0] == host:
        return f"{TYPE_LABEL[x['proxy']['type']]} {host}"
    return x["name"]


def slug(name, taken):
    """A connection id from its name: lowercase letters, digits, and '-', not in use yet."""
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = re.sub(r"^[^a-z]+", "", s)[:16].strip("-")
    s = s if len(s) > 1 else "akun"
    n, out = 1, s
    while out in taken:
        n += 1
        out = f"{s}-{n}"
    return out


# ------------------------------------------------------------------ addresses


def classify_ip(ip):
    """public | private | loopback. "loopback" also covers addresses that never make sense as a server (0.0.0.0, link-local, multicast)."""
    ip = ipaddress.ip_address(ip)
    if ip.version == 6:
        inner = ip.ipv4_mapped or ip.sixtofour or (ipaddress.ip_address(int(ip) & 0xFFFFFFFF) if ip in ipaddress.ip_network("64:ff9b::/96") else None)
        if inner is None and int(ip) >> 32 == 0:  # old style ::a.b.c.d, including :: and ::1
            return "loopback"
        if inner is not None:
            return classify_ip(inner)
    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast or ip in (ipaddress.ip_network("0.0.0.0/8") if ip.version == 4 else ipaddress.ip_network("ff00::/8")):
        return "loopback"
    if ip.version == 4 and ip in ipaddress.ip_network("240.0.0.0/4"):
        return "loopback"
    return "public" if ip.is_global else "private"


def lookup(host):
    return sorted({a[4][0].split("%")[0] for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})


# VPN server names are looked up directly from the Mac through encrypted DNS, not through macOS DNS: while All apps is on, macOS DNS goes through the connection
# itself, so after it drops the two would wait for each other.
OWN_DNS = ("https://1.1.1.1/dns-query", "https://8.8.8.8/dns-query")
PLAIN_DNS = ("udp://1.1.1.1:53", "udp://8.8.8.8:53")
LOCAL_NAMES = ("local", "lan", "home", "internal", "arpa", "localhost", "test", "invalid", "ts.net")


def public_name(host):
    """A host name on the internet: not an IP address and not a name of the local network, which only macOS DNS knows."""
    from labcli.core import active_tlds

    try:
        ipaddress.ip_address(host.strip("[]"))
        return False
    except ValueError:
        h = "." + host.lower().rstrip(".")
        return h.count(".") > 1 and not h.endswith(tuple("." + x for x in (*LOCAL_NAMES, *active_tlds())))


def resolve(hosts, seconds=RESOLVE_S, workers=32):
    """{host: [ip]}; a name without an answer by the time limit gets []. Daemon threads, so that a stuck DNS does not hold up lab."""
    out, todo, done = {}, queue.Queue(), queue.Queue()
    for h in dict.fromkeys(hosts):
        try:
            out[h] = [str(ipaddress.ip_address(h))]
        except ValueError:
            out[h] = []
            todo.put(h)
    names = todo.qsize()

    def work():
        while True:
            try:
                h = todo.get_nowait()
            except queue.Empty:
                return
            try:
                done.put((h, lookup(h)))
            except (OSError, UnicodeError):
                done.put((h, []))

    for _ in range(min(workers, names)):
        threading.Thread(target=work, daemon=True).start()
    end = time.monotonic() + seconds
    for _ in range(names):
        try:
            h, ips = done.get(timeout=max(0.01, end - time.monotonic()))
        except queue.Empty:
            break
        out[h] = ips
    return out


def address_problem(ips, manual):
    """Reason code for refusing an address, or "". One forbidden DNS answer is already enough to refuse it."""
    kinds = {classify_ip(i) for i in ips}
    if "loopback" in kinds:
        return "loopback"
    return "private" if "private" in kinds and not manual else ""


# ------------------------------------------------------------------ putting it together


def build(raws, manual, salt, resolver=None):
    """(server list, {code: number skipped}). Server: {key, name, insecure, proxy}. key = HMAC of the identity, so a selection survives a subscription update
    without revealing the address."""
    skipped = {}

    def skip(code, n=1):
        skipped[code] = skipped.get(code, 0) + n

    good = []
    if len(raws) > MAX_SERVERS * 4:
        skip("limit", len(raws) - MAX_SERVERS * 4)
        raws = raws[: MAX_SERVERS * 4]
    for r in raws:
        if isinstance(r, Bad):
            skip(r.args[0])
            continue
        try:
            p, insecure = clean(r)
        except Bad as e:
            skip(e.args[0])
            continue
        good.append((p, insecure, show_name(r.get("name"), p)))
    ips = (resolver or resolve)([p["server"] for p, _, _ in good])
    out, seen, names = [], {}, {}
    for p, insecure, name in good:
        why = address_problem(ips.get(p["server"], []), manual)
        if why:
            skip(why)
            continue
        if len(out) >= MAX_SERVERS:
            skip("limit")
            continue
        ident = "|".join((p["type"], name, p["server"], str(p["port"])))
        seen[ident] = seen.get(ident, 0) + 1
        key = hmac.new(salt.encode(), f"{ident}|{seen[ident]}".encode(), hashlib.sha256).hexdigest()[:12]
        names[name] = names.get(name, 0) + 1
        out.append({"key": key, "name": name if names[name] == 1 else f"{name} ({names[name]})", "insecure": insecure, "proxy": p})
    return out, skipped
