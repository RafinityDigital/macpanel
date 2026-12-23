"""Unduh isi langganan proxy dari URL yang tidak dipercaya.

- https saja, kecuali pengguna menyetujui http; dari https tidak pernah turun ke http.
- Nama host dipecahkan sekali, SEMUA alamatnya harus publik, lalu sambungan dibuka ke alamat yang sudah diperiksa itu juga (tidak ada celah DNS rebinding).
- Pengalihan diikuti paling banyak MAX_REDIRECTS kali dan tiap tujuan diperiksa ulang dari awal.
- Ukuran, jumlah pengalihan, dan waktu total dibatasi.
URL langganan adalah rahasia (biasanya memuat token): tidak pernah masuk ke argumen proses, log, atau teks galat.
"""

import base64
import http.client
import os
import re
import socket
import ssl
import threading
import time
import zlib
from urllib.parse import unquote, urljoin, urlsplit

from labcli import proxyacct

MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 4
TOTAL_S = 30
STEP_S = 12
USER_AGENT = "clash.meta/1.19 mihomo"  # penyedia memilih bentuk jawaban dari sini; ini yang menghasilkan YAML Clash lengkap

FETCH_TEXT = {
    "url": "URL langganan tidak valid",
    "http": "URL langganan memakai http tanpa enkripsi, jadi isinya bisa dibaca atau diubah di jalan; setujui dulu bila memang mau dipakai",
    "address": "URL langganan menunjuk ke jaringan lokal atau ke Mac ini sendiri; ditolak",
    "dns": "nama host langganan tidak ditemukan",
    "tls": "sertifikat TLS server langganan tidak bisa dipercaya",
    "timeout": "server langganan tidak menjawab sampai batas waktu",
    "connect": "tidak bisa tersambung ke server langganan",
    "redirect": "server langganan mengalihkan terlalu banyak atau ke alamat yang tidak valid",
    "size": "isi langganan terlalu besar",
    "status": "server langganan menjawab HTTP {code}",
}


class FetchError(Exception):
    """args[0] = kode di FETCH_TEXT, args[1] = kode HTTP untuk "status". Tidak pernah memuat URL."""

    def text(self):
        return FETCH_TEXT[self.args[0]].format(code=self.args[1] if len(self.args) > 1 else "")


def parse_url(url, allow_http):
    """(skema, host, port, jalur)."""
    try:
        u = urlsplit(url)
        host, port = u.hostname or "", u.port
    except ValueError:
        raise FetchError("url") from None
    if u.scheme not in ("http", "https") or not re.fullmatch(r"[\x21-\x7e]+", url) or u.username is not None or u.password is not None:
        raise FetchError("url")
    if u.scheme == "http" and not allow_http:
        raise FetchError("http")
    try:
        host = proxyacct.host_name(host)
    except proxyacct.Bad:
        raise FetchError("url") from None
    if not host or port == 0:
        raise FetchError("url")
    return u.scheme, host, port or (443 if u.scheme == "https" else 80), (u.path or "/") + ("?" + u.query if u.query else "")


def public_ips(host, lookup=None):
    try:
        ips = [host] if _is_ip(host) else (lookup or proxyacct.lookup)(host)
    except (OSError, UnicodeError):
        raise FetchError("dns") from None
    if not ips:
        raise FetchError("dns")
    if any(proxyacct.classify_ip(i) != "public" for i in ips):
        raise FetchError("address")
    return sorted(ips, key=lambda i: ":" in i)  # IPv4 dulu


def _is_ip(h):
    try:
        proxyacct.ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def tls_context():
    c = ssl.create_default_context()
    if not c.cert_store_stats().get("x509_ca") and os.path.exists("/etc/ssl/cert.pem"):
        c.load_verify_locations("/etc/ssl/cert.pem")
    return c


def _connect(ips, port, left):
    err: Exception = OSError()
    for ip in ips[:3]:
        try:
            return socket.create_connection((ip, port), timeout=min(STEP_S, max(0.1, left())))
        except OSError as e:
            err = e
    raise FetchError("timeout" if isinstance(err, TimeoutError) else "connect")


def _request(scheme, host, port, path, ips, left, context):
    """Satu permintaan GET ke alamat yang sudah diperiksa. Mengembalikan (kode, header, isi)."""
    sock = _connect(ips, port, left)
    conn = http.client.HTTPConnection(host, port)
    live = [sock]
    watchdog = threading.Timer(max(0.1, left()), _hang_up, (live,))  # server yang menetes pelan tidak bisa menahan lebih lama dari batas total
    watchdog.daemon = True
    watchdog.start()
    try:
        if scheme == "https":
            sock = live[0] = context.wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
            sock.do_handshake()
        conn.sock = sock
        shown = f"[{host}]" if ":" in host else host
        conn.request("GET", path, headers={"Host": shown if port in (80, 443) else f"{shown}:{port}", "User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity", "Connection": "close"})
        r = http.client.HTTPResponse(sock, method="GET")  # bukan conn.getresponse(): itu menutup soketnya, padahal batas waktunya masih diatur di bawah
        r.begin()
        if r.status != 200:
            return r.status, r.headers, b""
        buf = bytearray()
        while True:
            if left() <= 0:
                raise FetchError("timeout")
            sock.settimeout(min(STEP_S, max(0.1, left())))
            part = r.read1(65536)
            if not part:
                break
            buf += part
            if len(buf) > MAX_BYTES:
                raise FetchError("size")
        if left() <= 0:
            raise FetchError("timeout")
        if r.length:  # terputus sebelum selesai: daftar yang terpotong tidak boleh menggantikan yang lama
            raise FetchError("connect")
        return 200, r.headers, _plain(bytes(buf), r.headers.get("Content-Encoding", ""))
    except ssl.SSLCertVerificationError:
        raise FetchError("tls") from None
    except TimeoutError:
        raise FetchError("timeout") from None
    except ssl.SSLError:
        raise FetchError("timeout" if left() <= 0 else "tls") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise FetchError("timeout" if left() <= 0 else "connect") from None
    finally:
        watchdog.cancel()
        conn.close()
        sock.close()


def _hang_up(live):
    try:
        socket.socket.shutdown(live[0], socket.SHUT_RDWR)
    except OSError:
        pass


def _plain(body, encoding):
    """Sebagian server tetap mengirim gzip walau diminta identity. Hasil bukaannya ikut dibatasi (bom gzip)."""
    if encoding.strip().lower() not in ("gzip", "x-gzip"):
        return body
    try:
        d = zlib.decompressobj(31)
        out = d.decompress(body, MAX_BYTES + 1)
    except zlib.error:
        raise FetchError("connect") from None
    if len(out) > MAX_BYTES:
        raise FetchError("size")
    return out


def usage_of(value, now=None):
    """Header Subscription-Userinfo -> {"used", "total", "expire"}; hanya angka yang masuk akal."""
    d = {k: int(v) for k, v in re.findall(r"\b(upload|download|total|expire)\s*=\s*([0-9]{1,18})\b", value or "")}
    out = {}
    if "upload" in d or "download" in d:
        out["used"] = d.get("upload", 0) + d.get("download", 0)
    if d.get("total"):
        out["total"] = d["total"]
    if 1_000_000_000 < d.get("expire", 0) < 32_503_680_000:
        out["expire"] = d["expire"]
    return out


def title_of(headers):
    """Nama langganan dari penyedianya (Profile-Title, atau nama berkas), atau "". Belum disaring: pemanggil yang membersihkannya."""
    raw = headers.get("Profile-Title") or ""
    if raw.lower().startswith("base64:"):
        try:
            return base64.b64decode(raw[7:] + "=" * (-len(raw[7:]) % 4)).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return ""
    if raw:
        return raw
    cd = headers.get("Content-Disposition") or ""
    m = re.search(r"filename\*=UTF-8''([^;]+)", cd, re.I) or re.search(r'filename="?([^";]+)', cd, re.I)
    return re.sub(r"\.(?:ya?ml|txt|conf)$", "", unquote(m[1]), flags=re.I) if m else ""


def fetch(url, allow_http=False, lookup=None, context=None, now=time.monotonic):
    """(teks, usage; ditambah "title" bila penyedia memberi nama). Melempar FetchError."""
    end = now() + TOTAL_S
    left = lambda: end - now()  # noqa: E731
    secure = False
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, port, path = parse_url(url, allow_http and not secure)
        secure = secure or scheme == "https"
        ips = public_ips(host, lookup)
        code, headers, body = _request(scheme, host, port, path, ips, left, context or tls_context())
        if code in (301, 302, 303, 307, 308):
            try:
                url = urljoin(url, headers.get("Location", ""))
            except ValueError:
                raise FetchError("redirect") from None
            if left() <= 0:
                raise FetchError("timeout")
            continue
        if code != 200:
            raise FetchError("status", code)
        usage, title = usage_of(headers.get("Subscription-Userinfo")), title_of(headers)
        return body.decode("utf-8", "replace"), {**usage, "title": title} if title else usage
    raise FetchError("redirect")
