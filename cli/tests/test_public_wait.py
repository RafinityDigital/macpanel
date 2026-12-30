"""A temporary address that Cloudflare has not announced yet: what is said about it, and that its time limit waits. The tunnel process is the real one, behind the launchd,
the cloudflared and the DNS over HTTPS of pubbox.py."""

import http.server
import json
import threading
import time
from types import SimpleNamespace

import pytest
from labcli import public, publicdomain
from pubbox import Box

NAME = "run-1.trycloudflare.com"


@pytest.fixture
def box(tmp_path, monkeypatch):
    b = Box(tmp_path, monkeypatch.setattr, temporary=True)
    monkeypatch.setattr(public, "HURRY", 2)
    yield b
    b.close()


def state(box):
    return box.P.read_state("toko") or {}


def row(box, capsys):
    return json.loads(box.lab(capsys, "status", "--json")[1])["tunnels"][0]


def starts(box):
    f = box.root / "calls.jsonl"
    return sum('"temp": ' in ln for ln in f.read_text().splitlines())


# ---------------------------------------------------------------- the command and the process


def test_an_address_that_is_not_announced_yet_is_not_called_open(box, capsys):
    box.api.dns = "unknown"
    t0 = time.time()
    rc, out = box.lab(capsys, "on", "toko", "--ttl", "60")
    assert rc == 0 and time.time() - t0 < 8 and "menunggu Cloudflare" in out and f"https://{NAME}" in out and "terbuka ke publik" not in out, out
    r = row(box, capsys)
    assert r["reach"] is False and abs(r["wait_since"] - t0) < 8 and r["url"] == f"https://{NAME}" and r["active"]
    assert r["seconds_left"] == 3600 and r["expires"] > time.time() + 3600, "the limit has not started"
    time.sleep(1.2)
    assert row(box, capsys)["seconds_left"] == 3600
    rc, out = box.lab(capsys, "on", "toko", "--ttl", "60")
    assert rc == 0 and "menunggu Cloudflare" in out and starts(box) == 1, "pressing again does not make a new address"
    assert "(menunggu Cloudflare)" in box.lab(capsys, "status")[1]

    box.api.dns = "known"
    assert box.until(lambda: state(box).get("reach") is True, 12)
    r, now = row(box, capsys), time.time()
    assert r["reach"] is True and r["wait_since"] == 0 and 3590 <= r["seconds_left"] <= 3600 and abs(r["expires"] - now - 3600) < 5
    assert starts(box) == 1 and r["url"] == f"https://{NAME}", "the same tunnel, never started again"
    n = len(box.api.calls)
    time.sleep(1.5)
    assert len(box.api.calls) == n and {*box.api.calls} == {f"DNS {NAME}"}, "once it is known nobody is asked anymore"


def test_an_address_that_opens_at_once_is_open(box, capsys):
    rc, out = box.lab(capsys, "on", "toko", "--ttl", "60")
    assert rc == 0 and "terbuka ke publik sampai" in out and "menunggu" not in out and row(box, capsys)["reach"] is True


def test_when_nobody_can_be_asked_that_is_said(box, capsys):
    box.api.dns = ""
    rc, out = box.lab(capsys, "on", "toko", "--ttl", "60")
    assert rc == 0 and "DNS umum tidak bisa ditanyai" in out and f"https://{NAME}" in out, out
    r = row(box, capsys)
    assert r["reach"] is None and r["wait_since"] == 0 and r["url"]


def test_a_tunnel_that_is_still_connecting_goes_on_by_itself(box, capsys):
    box.ctl(unconnected=True)
    rc, out = box.lab(capsys, "on", "toko", "--ttl", "60")
    assert rc == 0 and "masih menyambung" in out and "https://" not in out, out
    r = row(box, capsys)
    assert (r["url"], r["reach"], r["wait_since"]) == ("", None, 0) and starts(box) == 1


def test_without_a_limit_there_is_only_the_waiting(box, capsys):
    box.api.dns = "unknown"
    out = box.lab(capsys, "on", "toko", "--ttl", "0")[1]
    assert "menunggu Cloudflare" in out and "atas waktu" not in out
    r = row(box, capsys)
    assert r["forever"] and r["expires"] == 0 and r["reach"] is False
    box.api.dns = "known"
    assert box.until(lambda: state(box).get("reach") is True, 12) and row(box, capsys)["forever"]


def test_the_limit_can_be_changed_while_waiting(box, capsys):
    box.api.dns = "unknown"
    box.lab(capsys, "on", "toko", "--ttl", "60")
    capsys.readouterr()
    public.retime(SimpleNamespace(name="toko", minutes=30))
    assert "dihitung sesudah" in capsys.readouterr().out and row(box, capsys)["seconds_left"] == 1800
    box.api.dns = "known"
    assert box.until(lambda: state(box).get("reach") is True, 12)
    assert 1790 <= row(box, capsys)["seconds_left"] <= 1800


def test_closing_works_while_waiting(box, capsys):
    box.api.dns = "unknown"
    box.lab(capsys, "on", "toko", "--ttl", "60")
    assert box.lab(capsys, "off", "toko")[0] == 0 and state(box) == {} and not box.P.conf_path("toko").exists()


# ---------------------------------------------------------------- when the limit starts all the same


@pytest.fixture
def waiting(tmp_path, monkeypatch):
    """A tunnel with a limit of 60 minutes that got its address just now, a clock, and an answer of the DNS."""
    w = SimpleNamespace(now=1_000_000.0, known=False)
    monkeypatch.setattr(public, "PUBLIC_DIR", tmp_path)
    monkeypatch.setattr(public.D, "announced", lambda host: w.known)
    monkeypatch.setattr(public, "time", SimpleNamespace(time=lambda: w.now, sleep=time.sleep, strftime=time.strftime, localtime=time.localtime))
    public.write_state("toko", {"port": 8450, "ttl_min": 60, "started": 1, "expires": public.latest(60), "clock": 0, "url": ""})
    public.connected("toko", f"https://{NAME}")
    w.state = lambda: public.read_state("toko")
    return w


def test_the_limit_waits_half_an_hour_at_most(waiting):
    since, heard = waiting.now, waiting.now
    for minute in range(30):
        waiting.now = since + minute * 60
        again, heard = public.look("toko", NAME, heard)
        assert public.held(waiting.state()) and waiting.now < again <= waiting.now + 15 and not public.over("toko"), minute
    waiting.now = since + 30 * 60
    again, heard = public.look("toko", NAME, heard)
    st = waiting.state()
    assert not public.held(st) and st["expires"] == waiting.now + 3600 and st["reach"] is False and heard, "still not announced, and still asked for"
    waiting.now += 600
    waiting.known = True
    assert public.look("toko", NAME, heard)[1] == 0
    assert waiting.state()["reach"] is True and waiting.state()["expires"] == since + 30 * 60 + 3600, "the limit does not start twice"


def test_without_an_answer_the_limit_starts_soon(waiting):
    since, heard, waiting.known = waiting.now, waiting.now, None
    waiting.now = since + 60
    again, heard = public.look("toko", NAME, heard)
    assert public.held(waiting.state()) and heard == since
    waiting.now = since + 120
    public.look("toko", NAME, heard)
    assert waiting.state()["expires"] == waiting.now + 3600 and waiting.state()["reach"] is None


def test_even_without_its_process_the_address_does_not_stay_open(waiting):
    """What is in the state is an end in any case: 30 minutes of waiting and the limit."""
    waiting.now += 90 * 60 - 1
    assert not public.over("toko")
    waiting.now += 2
    assert public.over("toko")


def test_an_answer_about_an_older_address_changes_nothing(waiting):
    public.update_state("toko", url="https://run-2.trycloudflare.com")
    before, waiting.known = waiting.state(), True
    public.look("toko", NAME, waiting.now)
    assert waiting.state() == before


@pytest.mark.parametrize("ttl", [None, "60", 0, True, 99999, 1])
def test_a_state_without_a_usable_limit_keeps_the_end_that_it_has(waiting, ttl):
    """0 minutes would mean open forever."""
    end = int(waiting.now) + 100
    public.write_state("toko", {"port": 8450, "ttl_min": ttl, "started": 1, "expires": end, "url": "", "clock": 0})
    public.connected("toko", f"https://{NAME}")
    waiting.known = True
    public.look("toko", NAME, waiting.now)
    assert waiting.state()["expires"] == end


def test_a_tunnel_of_an_older_version_keeps_its_time(waiting, monkeypatch):
    end = int(waiting.now) + 100
    public.write_state("toko", {"port": 8450, "ttl_min": 60, "started": 1, "expires": end, "url": "https://a-b.trycloudflare.com", "live": True})
    monkeypatch.setattr(public, "loaded", lambda n: True)
    r = public.status_rows()[0]
    assert (r["reach"], r["wait_since"], r["seconds_left"]) == (None, 0, 100)


def test_a_tunnel_with_a_limit_that_never_connects_ends(box, capsys, monkeypatch):
    """Its limit has not started, so nothing else would end it."""
    box.ctl(unconnected=True)
    box.P.write_state("toko", {"port": 8450, "ttl_min": 60, "started": 1, "expires": public.latest(60), "clock": 0, "url": ""})
    monkeypatch.setattr(public, "CONNECT", 1)
    t0 = time.time()
    public.tunnel("toko", 8450, {"p": None})
    assert time.time() - t0 < 10 and "tidak tersambung" in capsys.readouterr().out


# ---------------------------------------------------------------- the question


@pytest.fixture
def resolver(monkeypatch):
    """Two resolvers that answer what the test says, and remember what they were asked."""
    r = SimpleNamespace(says=[None, None], asked=[])

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            n = self.server.n
            r.asked.append((n, self.path, self.headers["Accept"]))
            self.send_response(200 if r.says[n] is not None else 500)
            self.end_headers()
            self.wfile.write((r.says[n] or "").encode())

        def log_message(self, *a):
            pass

    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in range(2)]
    for n, s in enumerate(servers):
        s.n = n
        threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(publicdomain, "DOH", tuple(f"http://127.0.0.1:{s.server_address[1]}/dns-query" for s in servers))
    yield r
    for s in servers:
        s.shutdown()
        s.server_close()


A, SOA = {"name": NAME, "type": 1, "TTL": 60, "data": "203.0.113.9"}, {"name": "x", "type": 6, "TTL": 60, "data": "x"}


@pytest.mark.parametrize(
    "d, want",
    [
        ({"Status": 0, "Answer": [A]}, True),
        ({"Status": 0, "Answer": [{**A, "type": 28, "data": "2001:db8::1"}]}, True),
        ({"Status": 3, "Authority": [SOA]}, False),
        ({"Status": 0}, False),
        ({"Status": 0, "Answer": [{**A, "type": 5, "data": "contoh.com."}]}, False),
        ({"Status": 0, "Answer": []}, False),
        ({"Status": 0, "Answer": 7}, False),
    ],
    ids=["A", "AAAA", "no such name", "no answer", "only a CNAME", "empty", "odd"],
)
def test_what_the_public_dns_says(resolver, d, want):
    resolver.says[0] = json.dumps(d)
    assert publicdomain.announced(NAME) is want
    assert resolver.asked == [(0, f"/dns-query?name={NAME}&type=A", "application/dns-json")]


@pytest.mark.parametrize("bad", [None, "", "{", "[]", '{"Status": 2}', '{"Status": 5}', "7"], ids=str)
def test_a_resolver_with_a_problem_is_not_an_answer(resolver, bad):
    resolver.says[0] = bad
    assert publicdomain.announced(NAME) is None and [n for n, *_ in resolver.asked] == [0, 1]
    resolver.says[1] = json.dumps({"Status": 0, "Answer": [A]})
    assert publicdomain.announced(NAME) is True


def test_the_question_goes_to_cloudflare_over_https():
    """conftest.py empties the list, so that no test asks the internet."""
    src = open(publicdomain.__file__).read()
    assert publicdomain.DOH == () and '"https://cloudflare-dns.com/dns-query"' in src
