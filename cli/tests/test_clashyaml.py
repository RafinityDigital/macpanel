"""Tests of the YAML reader for untrusted Clash files: common forms are read exactly, dangerous or ambiguous ones are rejected, and it never hangs."""

import time

import pytest
from labcli.clashyaml import YamlError, looks_like, read_proxies

FULL = """# profil
port: 7890
tun: {enable: true}
x: &base {a: 1}
dns:
  nameserver:
    - 1.1.1.1
proxies:
  - name: "SG 01"
    type: trojan
    server: sg.example.com   # komentar
    port: 443
    password: pa#ss:word
    ws-opts:
      path: /x?ed=2048
      headers: {Host: a.example}
    alpn:
    - h2
    - http/1.1
  - {name: '🇸🇬 It''s', type: ss, port: 1, password: !<str> 0123, l: [a, "b,c",], udp: true}
proxy-groups:
  - <<: *base
rules:
  - MATCH,DIRECT
"""


def test_full_file_reads_only_proxies():
    a, b = read_proxies(FULL)
    assert a == {
        "name": "SG 01",
        "type": "trojan",
        "server": "sg.example.com",
        "port": "443",
        "password": "pa#ss:word",
        "ws-opts": {"path": "/x?ed=2048", "headers": {"Host": "a.example"}},
        "alpn": ["h2", "http/1.1"],
    }
    assert b == {"name": "🇸🇬 It's", "type": "ss", "port": "1", "password": "0123", "l": ["a", "b,c"], "udp": "true"}  # 0123 does not become a number


@pytest.mark.parametrize(
    "text",
    [
        "- {name: a, type: ss, server: b}\n",
        "  - name: a\n    type: ss\n    server: b\n",
        "---\n- name: a\n  type: ss\n  server: b\n",
        "name: a\ntype: ss\nserver: b\n",
        "{name: a, type: ss, server: b}",
        '{"proxies":[{"name":"a","type":"ss","server":"b"}],"dns":{}}',
        '[{"name":"a","type":"ss","server":"b"}]',
        "proxies: [{name: a, type: ss, server: b}]\nrules: []\n",
        "\ufeffproxies:\r\n- name: a\r\n  type: ss\r\n  server: b\r\n",
        "proxies:\n-\n  name: a\n  type: ss\n  server: b\n",
        "'proxies':\n  # x\n  - name: a\n\n    type: ss\n    server: b",
    ],
)
def test_partial_forms(text):
    assert looks_like(text)
    assert read_proxies(text) == [{"name": "a", "type": "ss", "server": "b"}]


def test_escapes_and_json_surrogates():
    assert read_proxies(r'proxies: [{a: "\U0001F1F8\ud83c\uddec\x41\n\"", b: "\/"}]') == [{"a": '🇸🇬A\n"', "b": "/"}]


@pytest.mark.parametrize("text", ["proxies:\n", "proxies: []\n", "proxies: ~\n", "proxies:\nrules: []\n", ""])
def test_empty(text):
    assert read_proxies(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "proxies:\n - &a {b: 1}\n",
        "proxies:\n - *a\n",
        "proxies:\n - <<: x\n",
        "proxies:\n - a: |\n    x\n",
        "proxies:\n - a: !!python/object/apply:os.system [id]\n",
        "proxies:\n - a: !!binary xx\n",
        "proxies:\n - a: 1\n   a: 2\n",
        "proxies: []\nproxies: []\n",
        "proxies:\n\t- a: 1\n",
        "proxies:\n - a: 'x\n",
        "proxies:\n - {a: 1\n",
        "proxies:\n - a: x\n     y\n",
        'proxies:\n - a: "\\q"\n',
        "proxies: teks\n",
        "port: 1\n",
        "<html><body>x</body></html>",
        "- a: 1\nb: 2\n",
    ],
)
def test_ambiguous_or_dangerous_is_refused(text):
    with pytest.raises(YamlError):
        read_proxies(text)


def test_error_never_quotes_content():
    with pytest.raises(YamlError) as e:
        read_proxies("proxies:\n - password: 'RAHASIA\n")
    assert "RAHASIA" not in str(e.value) and "2" in str(e.value)


@pytest.mark.parametrize(
    "text",
    [
        "proxies: " + "[" * 100000,
        "proxies:\n" + "".join(" " * i + "-\n" for i in range(2000)),
        '{"proxies":' + "[" * 100000,
        'proxies: "' + "\\x" * 100000,
        "proxies:\n - a: " + ":" * 300000,
        "proxies:\n - " + "#" * 300000,
        "proxies:\n" + " \n" * 300000 + "x",
        "proxies:\n" + "- {a: b}\n" * 100000,
        " " * 500000 + "-",
        "- " * 200000,
    ],
)
def test_hostile_sizes_finish_quickly(text):
    t = time.monotonic()
    looks_like(text)
    try:
        read_proxies(text)
    except YamlError:
        pass
    assert time.monotonic() - t < 8


@pytest.mark.parametrize("text", ["trojan://a@b.example:443#x", "dmxlc3M6Ly9h", "https://sub.example/x?token=y", "ss://YWJj\nvless://x"])
def test_links_are_not_mistaken_for_yaml(text):
    assert not looks_like(text)
