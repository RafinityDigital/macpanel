"""Tests of the proxy account reader: every protocol, broken and dangerous input, forbidden addresses, display names. No network."""

import base64
import json
import os
import random
import subprocess

import pytest
from labcli import mihomo as M
from labcli import proxyacct as A

PIN = "ab" * 32
UUID = "11111111-2222-4333-8444-555555555555"
PBK = "A" * 43


def b64(s, url=False):
    raw = (base64.urlsafe_b64encode if url else base64.b64encode)(s.encode()).decode()
    return raw.rstrip("=") if url else raw


def one(link):
    return A.clean(A.parse_link(link))


def vmess(**k):
    d = {
        "v": "2",
        "ps": "SG 01",
        "add": "sg.example.com",
        "port": "443",
        "id": UUID,
        "aid": "0",
        "scy": "auto",
        "net": "ws",
        "type": "none",
        "host": "cdn.example.com",
        "path": "/ws",
        "tls": "tls",
        "sni": "",
        "alpn": "",
        "fp": "",
    }
    return "vmess://" + b64(json.dumps({**d, **k}))


def code(link):
    with pytest.raises(A.Bad) as e:
        one(link)
    return e.value.args[0]


# ---- every protocol


def test_trojan_link():
    p, insecure = one(f"trojan://p%40ss%23word@tj.example.com:8443?security=tls&type=ws&host=cdn.example.com&path=%2Fa%3Fed%3D2048&sni=tj.example.com&alpn=h2%2Chttp%2F1.1&fp=chrome&pcs={PIN}#SG%2001")
    assert not insecure and p == {
        "type": "trojan",
        "server": "tj.example.com",
        "port": 8443,
        "password": "p@ss#word",
        "sni": "tj.example.com",
        "alpn": ["h2", "http/1.1"],
        "fingerprint": PIN,
        "client-fingerprint": "chrome",
        "network": "ws",
        "ws-opts": {"path": "/a", "max-early-data": 2048, "early-data-header-name": "Sec-WebSocket-Protocol", "headers": {"Host": "cdn.example.com"}},
    }
    assert one("trojan://pw@tj.example.com")[0] == {"type": "trojan", "server": "tj.example.com", "port": 443, "password": "pw"}


def test_vless_reality_vision_and_grpc():
    p, _ = one(f"vless://{UUID}@vl.example.com:443?encryption=none&security=reality&flow=xtls-rprx-vision&type=tcp&sni=www.example.org&pbk={PBK}&sid=0a1b&fp=firefox#x")
    assert p == {
        "type": "vless",
        "server": "vl.example.com",
        "port": 443,
        "uuid": UUID,
        "tls": True,
        "servername": "www.example.org",
        "client-fingerprint": "firefox",
        "reality-opts": {"public-key": PBK, "short-id": "0a1b"},
        "flow": "xtls-rprx-vision",
    }
    p, _ = one(f"vless://{UUID}@[2606:4700::1]:443?security=tls&type=grpc&serviceName=svc%2Fa#x")
    assert p["server"] == "2606:4700::1" and p["network"] == "grpc" and p["grpc-opts"] == {"grpc-service-name": "svc/a"}
    p, _ = one(f"vless://{UUID}@vl.example.com:80?type=ws&path=%2F")
    assert "tls" not in p and A.is_plain(p)


def test_vmess_json_and_new_style():
    p, _ = one(vmess())
    assert p == {
        "type": "vmess",
        "server": "sg.example.com",
        "port": 443,
        "uuid": UUID,
        "alterId": 0,
        "cipher": "auto",
        "tls": True,
        "servername": "cdn.example.com",
        "network": "ws",
        "ws-opts": {"path": "/ws", "headers": {"Host": "cdn.example.com"}},
    }
    assert one(vmess(port=8080, aid=64, tls="", net="tcp"))[0] == {"type": "vmess", "server": "sg.example.com", "port": 8080, "uuid": UUID, "alterId": 64, "cipher": "auto"}
    assert one(vmess(net="tcp", type="http", tls="", path="/x"))[0]["http-opts"] == {"method": "GET", "path": ["/x"], "headers": {"Host": ["cdn.example.com"]}}
    assert one(vmess(net="grpc", path="svc"))[0]["grpc-opts"] == {"grpc-service-name": "svc"}
    assert one(f"vmess://{UUID}@vm.example.com:443?encryption=auto&security=tls&type=tcp#x")[0]["tls"] is True


def test_shadowsocks_sip002_legacy_and_plugin():
    want = {"type": "ss", "server": "ss.example.com", "port": 8388, "cipher": "aes-256-gcm", "password": "p@ss/w:d"}
    assert one(f"ss://{b64('aes-256-gcm:p@ss/w:d', True)}@ss.example.com:8388#x")[0] == want
    assert one(f"ss://{b64('aes-256-gcm:p@ss/w:d')}@ss.example.com:8388/?x=1#x")[0] == want
    assert one("ss://aes-256-gcm:p%40ss%2Fw%3Ad@ss.example.com:8388#x")[0] == want
    assert one(f"ss://{b64('aes-256-gcm:p@ss/w:d@ss.example.com:8388')}#x")[0] == want
    p = one(f"ss://{b64('aes-128-gcm:x', True)}@ss.example.com:1/?plugin=obfs-local%3Bobfs%3Dhttp%3Bobfs-host%3Da.example#x")[0]
    assert p["plugin"] == "obfs" and p["plugin-opts"] == {"mode": "http", "host": "a.example"}
    p = one(f"ss://{b64('aes-128-gcm:x', True)}@ss.example.com:1/?plugin=v2ray-plugin%3Btls%3Bhost%3Da.example%3Bpath%3D%2Fw#x")[0]
    assert p["plugin-opts"] == {"mode": "websocket", "path": "/w", "mux": True, "host": "a.example", "tls": True}


@pytest.mark.parametrize("scheme", ["hysteria2", "hy2", "HY2"])
def test_hysteria2(scheme):
    p, insecure = one(f"{scheme}://user:pw@hy.example.com:443,5000-6000/?obfs=salamander&obfs-password=o1&sni=a.example&pinSHA256={':'.join([PIN[:2]] * 32).upper()}&insecure=1#x")
    assert not insecure  # a pin replaces the normal check
    assert p == {
        "type": "hysteria2",
        "server": "hy.example.com",
        "port": 443,
        "password": "user:pw",
        "sni": "a.example",
        "fingerprint": PIN,
        "ports": "443,5000-6000",
        "obfs": "salamander",
        "obfs-password": "o1",
    }
    assert one("hy2://pw@hy.example.com")[0]["port"] == 443


# ---- certificates


def test_asking_to_skip_certificates_is_reported_and_never_copied():
    for link in (
        "trojan://pw@a.example:1?allowInsecure=1",
        "hy2://pw@a.example:1?insecure=1",
        f"vless://{UUID}@a.example:1?security=tls&allowInsecure=true",
        vmess(allowInsecure=True),
        vmess(verify_cert=False),
    ):
        p, insecure = one(link)
        assert insecure and "skip-cert-verify" not in json.dumps(p)
    p, insecure = A.clean(
        {
            "type": "ss",
            "server": "a.example",
            "port": 1,
            "cipher": "aes-128-gcm",
            "password": "x",
            "plugin": "v2ray-plugin",
            "plugin-opts": {"mode": "websocket", "tls": True, "skip-cert-verify": True},
        }
    )
    assert insecure and "skip-cert-verify" not in json.dumps(p)
    # Reality checks the server with its own key; without TLS there is no certificate at all
    assert not one(f"vless://{UUID}@a.example:1?security=reality&pbk={PBK}&allowInsecure=1")[1]
    assert not one(f"vless://{UUID}@a.example:1?allowInsecure=1")[1]


@pytest.mark.parametrize("bad", ["ab" * 31, "zz" * 32, "SHA256:abc", "chrome", "ab" * 33])
def test_a_malformed_pin_is_refused_not_ignored(bad):
    assert code(f"trojan://pw@a.example:1?pcs={bad}") == "pin"
    with pytest.raises(A.Bad, match="pin"):
        A.clean({"type": "trojan", "server": "a.example", "port": 1, "password": "x", "fingerprint": bad})


# ---- broken and dangerous input


@pytest.mark.parametrize(
    "link,why",
    [
        ("trojan://", "field"),
        ("trojan://@a.example:443", "field"),
        ("trojan://pw@:443", "field"),
        ("trojan://pw@a.example:0", "field"),
        ("trojan://pw@a.example:65536", "field"),
        ("trojan://pw@a.example:abc", "field"),
        ("trojan://p%FFw@a.example:443", "field"),
        ("trojan://p%0Aw@a.example:443", "field"),
        ("trojan://p%E2%80%A8w@a.example:443", "field"),
        ("trojan://pw@a.example:443?security=none", "type"),
        ("trojan://pw@a.example:443?type=kcp", "type"),
        ("trojan://pw@a.example:443?type=ws&host=a%22b", "field"),
        ("trojan://pw@a b:443", "host"),
        ("trojan://pw@-a.example:443", "host"),
        (f"trojan://pw@{'a' * 300}:443", "host"),
        ("trojan://pw@127.1:443", "host"),
        ("trojan://pw@2130706433:443", "host"),
        ("trojan://pw@0x7f000001:443", "host"),
        ("trojan://pw@0177.0.0.1:443", "host"),
        (f"vless://{UUID}@a.example", "field"),
        (f"vless://{'x' * 40}@a.example:1", "field"),
        (f"vless://{UUID}@a.example:1?security=reality", "field"),
        (f"vless://{UUID}@a.example:1?security=reality&pbk=pendek", "field"),
        (f"vless://{UUID}@a.example:1?security=reality&pbk={PBK}&sid=xyz", "field"),
        (f"vless://{UUID}@a.example:1?security=tls&flow=xtls-rprx-direct", "type"),
        (f"vless://{UUID}@a.example:1?security=xtls", "type"),
        ("vmess://bukan-base64!!", "field"),
        ("vmess://" + b64("[1,2]"), "field"),
        ("vmess://" + b64("[" * 5000), "field"),
        (vmess(port="443; rm"), "field"),
        (vmess(add={"a": 1}), "host"),
        (vmess(scy="rot13"), "type"),
        (vmess(aid="-1"), "field"),
        ("ss://" + b64("aes-256-gcm") + "@a.example:1", "field"),
        ("ss://" + b64("none:x") + "@a.example:1", "type"),
        ("ss://" + b64("aes-256-gcm:") + "@a.example:1", "field"),
        ("ss://" + b64("aes-256-gcm:x") + "@a.example:1?plugin=sh%3Bcmd%3Did", "type"),
        ("hy2://pw@a.example:1?obfs=xor", "type"),
        ("hy2://pw@a.example:1-99999", "field"),
        ("ssr://abc", "type"),
        ("https://a.example/x", "type"),
        ("file:///etc/passwd", "type"),
        ("trojan://" + "a" * 20000 + "@a.example:1", "field"),
        ("bukan tautan", "field"),
    ],
)
def test_malformed_links(link, why):
    assert code(link) == why


def test_fuzz_never_raises_anything_but_bad():
    rnd = random.Random(3)
    seeds = [
        f"trojan://pw@a.example:443?type=ws&path=%2F&pcs={PIN}#n",
        f"vless://{UUID}@a.example:443?security=reality&pbk={PBK}#n",
        vmess(),
        f"ss://{b64('aes-256-gcm:x')}@a.example:1#n",
        "hy2://pw@a.example:443,5-6/?obfs=salamander#n",
    ]
    for _ in range(20000):
        s = list(rnd.choice(seeds))
        for _ in range(rnd.randint(1, 5)):
            i = rnd.randrange(len(s))
            s[i] = rnd.choice(["", "%", "@", ":", "/", "?", "#", "[", "]", "\x00", "é", "=", "&", "%zz", "9" * 9, " "])
        try:
            p, _ = one("".join(s))
        except A.Bad as e:
            assert e.args[0] in A.SKIP_TEXT
            continue
        assert json.dumps(p, ensure_ascii=False).isprintable()


def test_only_allow_listed_fields_survive():
    raw = {
        "type": "trojan", "name": "x", "server": "a.example", "port": 443, "password": "pw", "udp": True, "tfo": True, "mptcp": True, "ip-version": "ipv6",
        "dialer-proxy": "DIRECT", "interface-name": "en0", "routing-mark": 1, "smux": {"enabled": True}, "ca": "/etc/passwd", "ca-str": "x", "certificate": "/x.pem", "private-key": "/k.pem",
        "ech-opts": {"enable": True}, "ws-opts": {"path": "/", "headers": {"Host": "a.example", "X-Evil": "1"}}, "network": "ws", "exec": "id", "provider": {"path": "/tmp/x"},
    }  # fmt: skip
    p, _ = A.clean(raw)
    assert p == {"type": "trojan", "server": "a.example", "port": 443, "password": "pw", "network": "ws", "ws-opts": {"path": "/", "headers": {"Host": "a.example"}}}


@pytest.mark.parametrize("t", ["direct", "http", "socks5", "ssh", "wireguard", "tuic", "snell", "hysteria", "", None, ["trojan"], {"a": 1}])
def test_other_types_are_refused(t):
    with pytest.raises(A.Bad):
        A.clean({"type": t, "server": "a.example", "port": 443, "password": "x"})
    for raw in (None, "x", 1, []):
        with pytest.raises(A.Bad):
            A.clean(raw)


# ---- pasted content


def test_read_accounts_mixed_lines_base64_and_yaml():
    links = f"# catatan\ntrojan://pw@a.example:1#a\n\nssr://zzz\nvless://{UUID}@b.example:2#b\nsampah\n"
    raws = A.read_accounts(links)
    assert [r["name"] if isinstance(r, dict) else r.args[0] for r in raws] == ["a", "type", "b", "field"]
    wrapped = "\n".join(b64(links)[i : i + 60] for i in range(0, len(b64(links)), 60))
    assert len(A.read_accounts(wrapped)) == 4
    y = "proxies:\n - {name: a, type: trojan, server: a.example, port: 1, password: x}\ndns: {enable: true}\n"
    assert A.read_accounts(y) == A.read_accounts(b64(y)) == [{"name": "a", "type": "trojan", "server": "a.example", "port": "1", "password": "x"}]


@pytest.mark.parametrize(
    "body,why",
    [("", "empty"), ("  \n", "empty"), ("proxies: []", "empty"), ("<!DOCTYPE html><p>login", "html"), ("halo dunia", "unknown"), (b64(b64("halo")), "unknown"), ("proxies:\n  - a: &x 1", "yaml")],
)
def test_unreadable_bodies(body, why):
    with pytest.raises(A.Unreadable) as e:
        A.read_accounts(body)
    assert e.value.args[0] == why


def test_subscription_url_only_when_alone():
    assert A.subscription_url(" https://sub.example/x?token=a \n") == "https://sub.example/x?token=a"
    for s in ("https://a.example\nhttps://b.example", "ftp://a.example/x", "trojan://pw@a.example:1", "https://a b", "file:///etc/passwd", ""):
        assert A.subscription_url(s) == ""


# ---- addresses


@pytest.mark.parametrize(
    "ip,kind",
    [
        ("127.0.0.1", "loopback"), ("127.9.9.9", "loopback"), ("0.0.0.0", "loopback"), ("0.1.2.3", "loopback"), ("::1", "loopback"), ("::", "loopback"),
        ("::ffff:127.0.0.1", "loopback"), ("::127.0.0.1", "loopback"), ("64:ff9b::7f00:1", "loopback"), ("2002:7f00:1::", "loopback"),
        ("169.254.169.254", "loopback"), ("fe80::1", "loopback"), ("224.0.0.1", "loopback"), ("255.255.255.255", "loopback"), ("240.0.0.1", "loopback"), ("ff02::1", "loopback"),
        ("10.1.2.3", "private"), ("172.16.0.1", "private"), ("192.168.1.1", "private"), ("100.64.0.1", "private"), ("198.18.0.1", "private"), ("fd7a::1", "private"),
        ("::ffff:10.0.0.1", "private"), ("64:ff9b::a00:1", "private"), ("1.1.1.1", "public"), ("2606:4700:4700::1111", "public"), ("64:ff9b::101:101", "public"),
    ],
)  # fmt: skip
def test_classify_ip(ip, kind):
    assert A.classify_ip(ip) == kind


def test_private_only_for_manual_and_any_bad_answer_is_enough():
    assert A.address_problem(["10.0.0.1"], True) == "" and A.address_problem(["10.0.0.1"], False) == "private"
    assert A.address_problem(["1.1.1.1", "127.0.0.1"], True) == "loopback" and A.address_problem(["1.1.1.1", "10.0.0.1"], False) == "private"
    assert A.address_problem([], False) == ""


def test_resolve_times_out_without_hanging(monkeypatch):
    import threading

    hold = threading.Event()

    def lookup(h):
        if h == "macet.example":
            hold.wait(5)
        if h == "hilang.example":
            raise OSError
        return ["1.1.1.1"]

    monkeypatch.setattr(A, "lookup", lookup)
    got = A.resolve(["ok.example", "macet.example", "hilang.example", "10.0.0.1"], seconds=0.5)
    hold.set()
    assert got == {"ok.example": ["1.1.1.1"], "macet.example": [], "hilang.example": [], "10.0.0.1": ["10.0.0.1"]}


def test_build_filters_and_counts():
    raws = [A.parse_link(f"trojan://pw{i}@{h}:443#{n}") for i, (h, n) in enumerate([("a.example", "A"), ("lokal.example", "L"), ("lan.example", "P"), ("a.example", "A")])] + [A.bad("type")]
    ips = {"a.example": ["1.1.1.1"], "lokal.example": ["127.0.0.1"], "lan.example": ["192.168.1.2"]}
    got, skipped = A.build(raws, False, "s", lambda hosts: ips)
    assert [s["name"] for s in got] == ["A", "A (2)"] and len({s["key"] for s in got}) == 2 and skipped == {"type": 1, "loopback": 1, "private": 1}
    got, skipped = A.build(raws, True, "s", lambda hosts: ips)
    assert [s["name"] for s in got] == ["A", "P", "A (2)"] and skipped == {"type": 1, "loopback": 1}
    again, _ = A.build(raws, True, "s", lambda hosts: ips)
    other, _ = A.build(raws, True, "lain", lambda hosts: ips)
    assert [s["key"] for s in again] == [s["key"] for s in got] != [s["key"] for s in other]


def test_build_caps_the_number_of_servers():
    raws = [{"type": "trojan", "name": f"n{i}", "server": "1.1.1.1", "port": 443, "password": "x"} for i in range(A.MAX_SERVERS * 5)]
    got, skipped = A.build(raws, False, "s")
    assert str(A.MAX_SERVERS) in A.SKIP_TEXT["limit"]
    assert len(got) == A.MAX_SERVERS and skipped["limit"] == A.MAX_SERVERS * 4


# ---- what is displayed


def test_names_are_harmless_and_never_carry_secrets():
    p, _ = one("trojan://Rahasia99@tj.example.com:443")
    assert A.show_name("🇸🇬 Singapore 01", p) == "🇸🇬 Singapore 01"
    assert A.show_name("a\u202eb\x00c\n\td", p) == "abc d"
    assert len(A.show_name("x" * 500, p)) == A.NAME_MAX
    for n in ("", None, 5.5, {"a": 1}, "pw: rahasia99", "https://sub.example/?t=1", "tj.example.com:443", "\u200b", "Token: abc", "Bearer x", "key=1"):
        assert A.show_name(n, p) == "***.example.com"


@pytest.mark.parametrize("h,m", [("sg1.vpn.example.com", "***.example.com"), ("example.com", "ex***.com"), ("203.0.113.9", "203.0.*.*"), ("2606:4700::1", "2606:4700::*")])
def test_mask_host(h, m):
    assert A.mask_host(h) == m


# ---- every transport is accepted by the real mihomo


@pytest.mark.skipif(not os.access(M.BIN, os.X_OK), reason="mihomo is not installed")
def test_every_shape_passes_the_real_mihomo_check():
    k16, k32 = base64.b64encode(b"k" * 16).decode(), base64.b64encode(b"k" * 32).decode()
    links = [
        f"trojan://pw@a.example:1?type=ws&host=h.example&path=%2Fx%3Fed%3D99&pcs={PIN}&alpn=h2",
        "trojan://pw@a.example:1?type=grpc&serviceName=s&fp=qq",
        f"trojan://pw@a.example:1?security=reality&pbk={PBK}&sid=00",
        f"vless://{UUID}@a.example:1?security=reality&flow=xtls-rprx-vision&pbk={PBK}&sid=0a1b",
        f"vless://{UUID}@a.example:1?security=tls&type=xhttp&path=%2Fx&host=h.example&mode=auto&alpn=h2",
        f"vless://{UUID}@a.example:1?security=tls&type=httpupgrade&path=%2Fx&host=h.example",
        f"vless://{UUID}@a.example:1?security=tls&type=h2&path=%2Fx&host=h.example",
        f"vless://{UUID}@a.example:1?type=tcp&headerType=http&host=h.example",
        vmess(), vmess(net="h2"), vmess(net="grpc"), vmess(net="tcp", type="http", tls=""), vmess(scy="zero"),
        *(f"ss://{b64(c + ':pw')}@a.example:1" for c in A.SS_CIPHERS if not c.startswith("2022")),
        f"ss://{b64('2022-blake3-aes-128-gcm:' + k16)}@a.example:1",
        f"ss://{b64('2022-blake3-aes-256-gcm:' + k32 + ':' + k32)}@a.example:1",
        f"ss://{b64('2022-blake3-chacha20-poly1305:' + k32)}@a.example:1",
        f"ss://{b64('aes-128-gcm:x')}@a.example:1/?plugin=obfs-local%3Bobfs%3Dtls%3Bobfs-host%3Da.example",
        f"ss://{b64('aes-128-gcm:x')}@a.example:1/?plugin=v2ray-plugin%3Btls%3Bhost%3Da.example",
        f"hy2://pw@a.example:443,5000-6000/?obfs=salamander&obfs-password=o&pinSHA256={PIN}",
    ]  # fmt: skip
    raws = [A.parse_link(x) for x in links]
    raws += [
        {"type": "ss", "server": "a.example", "port": 1, "cipher": "aes-128-gcm", "password": "x", "plugin": "shadow-tls", "plugin-opts": {"host": "h.example", "password": "p", "version": 3}},
        {"type": "trojan", "server": "a.example", "port": 1, "password": "x", "ss-opts": {"enabled": True, "method": "aes-128-gcm", "password": 'é "\\ {}: #'}},
        {"type": "hysteria2", "server": "a.example", "port": 1, "password": "x", "up": "30 Mbps", "down": "200", "ports": "1-2", "hop-interval": 30},
        {"type": "ss", "server": "a.example", "port": 1, "cipher": "2022-blake3-aes-256-gcm", "password": "kunci-pendek"},
    ]
    servers, skipped = A.build(raws, False, "s", lambda hosts: {})
    assert not skipped and len(servers) == len(raws)
    for s in servers:
        s["insecure"] = s["proxy"]["type"] in ("trojan", "vmess", "hysteria2")
    left, dropped = M.prune(servers)  # mihomo refuses only the Shadowsocks 2022 key with the wrong length
    assert dropped == 1 and left == servers[:-1]
    assert subprocess.run([M.BIN, "-v"], capture_output=True).returncode == 0
