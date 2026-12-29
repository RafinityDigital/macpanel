"""panelctl against a fake server on loopback; the real panel is not touched."""

import importlib.machinery
import importlib.util
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "panelctl"


@pytest.fixture
def ctl(monkeypatch):
    loader = importlib.machinery.SourceFileLoader("panelctl_uji", str(SRC))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("panelctl_uji", loader))
    loader.exec_module(mod)
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    return mod


@pytest.fixture
def panel():
    """Fake server: POST -> 202 job 7; GET /api/jobs/7 -> the next answer from `replies` (the last one is repeated)."""

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, obj):
            b = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.reply(202, {"job": 7, "status": "antre"})

        def do_GET(self):
            srv.polls += 1
            r = srv.replies[min(srv.polls, len(srv.replies)) - 1]
            if r is None:  # the connection drops without an answer, like a panel that is restarting
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            self.reply(*r)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.polls, srv.replies = 0, []
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def job(status):
    return 200, {"id": 7, "status": status}


def wait(ctl, panel, *replies):
    panel.replies = list(replies)
    return ctl.Client(f"http://127.0.0.1:{panel.server_port}", "tiruan", None).run("POST", "/api/backups/run", {}, wait=True)


def test_wait_follows_a_queued_job_to_its_end(ctl, panel):
    """Regression: "antre" counted as finished, so --wait exited with 1 for an action that had not started yet and agents repeated it."""
    assert wait(ctl, panel, job("antre"), job("antre"), job("berjalan"), job("ok")) == (200, {"id": 7, "status": "ok"})
    assert panel.polls == 4


@pytest.mark.parametrize("status", ["gagal", "sebagian", "timeout", "terputus"])
def test_wait_reports_unsuccessful_endings(ctl, panel, status):
    assert wait(ctl, panel, job("berjalan"), job(status)) == (500, {"id": 7, "status": status})


def test_wait_survives_a_panel_restart(ctl, panel):
    down = [(502, "<html>502</html>"), None, (429, {"error": "x"}), (200, "bukan json")]
    assert wait(ctl, panel, job("berjalan"), *down, job("ok"))[0] == 200


@pytest.mark.parametrize(("reply", "polls"), [((502, "x"), 150), ((401, {"error": "token tidak valid"}), 1), ((404, {}), 1)])
def test_wait_gives_up_with_an_error_not_with_success(ctl, panel, capsys, reply, polls):
    with pytest.raises(SystemExit) as e:
        wait(ctl, panel, reply)
    assert e.value.code == 1 and panel.polls == polls
    assert json.loads(capsys.readouterr().err)["job"] == 7


def test_write_timeout_is_not_shorter_than_the_panel_proxy(ctl):
    conf = (SRC.parents[1] / "nginx/snippets/panel_proxy.conf").read_text()
    limit = int(conf.split("proxy_read_timeout ")[1].split("s;")[0])
    assert limit <= ctl.WRITE_TIMEOUT


@pytest.mark.parametrize(
    ("isi", "url"),
    [("test\n", "https://panel.test"), ("home.arpa", "https://panel.home.arpa"), (None, "https://panel.lab"), ("x/../y", "https://panel.lab"), ("", "https://panel.lab")],
)
def test_default_url_follows_the_domain_suffix(ctl, monkeypatch, tmp_path, isi, url):
    """After `macpanel domain set test` is done, panel.lab is no longer served; panelctl on the same Mac has to move along."""
    monkeypatch.setenv("MACPANEL_HOME", str(tmp_path))
    if isi is not None:
        (tmp_path / "server").mkdir()
        (tmp_path / "server/tld").write_text(isi)
    assert ctl.default_url() == url
