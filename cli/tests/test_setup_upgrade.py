"""`lab setup upgrade`: batas tunggu nginx situs panel diganti sekali, bisa diulang, dan dibatalkan bila nginx menolak."""

import subprocess
import types
from pathlib import Path

import pytest
from labcli import setup as S

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def site(tmp_path, monkeypatch):
    ops = tmp_path / "mp/server"
    for d in ("nginx/sites", "nginx/snippets", "panel/nginx/snippets"):
        (ops / d).mkdir(parents=True)
    (ops / "panel/nginx/snippets/panel_proxy.conf").write_text((REPO / "nginx/snippets/panel_proxy.conf").read_text())
    conf = ops / "nginx/sites/panel.conf"
    conf.write_text(
        f"server {{\n    include {ops}/nginx/snippets/panel_devices.conf;\n    location / {{\n        include {ops}/nginx/snippets/proxy.conf;\n        proxy_pass http://127.0.0.1:9100;\n    }}\n}}\n"
    )
    other = ops / "nginx/sites/api.conf"
    other.write_text(f"include {ops}/nginx/snippets/proxy.conf;\n")
    b = types.SimpleNamespace(ops=ops, conf=conf, other=other, calls=[], rc=0)
    monkeypatch.setattr(S, "OPS", ops)

    def sh(cmd, **k):
        b.calls.append(cmd[1:])
        return subprocess.CompletedProcess(cmd, b.rc if cmd[1] == "-t" else 0, "", "nginx: [emerg] rusak")

    monkeypatch.setattr(S, "sh", sh)
    return b


def test_only_the_panel_site_changes_and_repeating_is_a_no_op(site):
    before = site.other.read_text()
    S.panel_site()
    text = site.conf.read_text()
    assert f"include {site.ops}/nginx/snippets/panel_proxy.conf;" in text and "/proxy.conf;" not in text and "panel_devices.conf" in text
    assert site.other.read_text() == before and site.calls == [["-t"], ["-s", "reload"]]
    assert len(list((site.ops / "nginx").glob("panel.conf.bak-*"))) == 1
    site.calls.clear()
    S.panel_site()
    assert site.conf.read_text() == text and not site.calls


def test_a_rejected_change_is_undone(site):
    before, site.rc = site.conf.read_text(), 1
    with pytest.raises(S.SetupError, match="rusak"):
        S.panel_site()
    assert site.conf.read_text() == before and ["-s", "reload"] not in site.calls
    assert [p.name for p in site.conf.parent.iterdir() if p.name.startswith(".")] == []


def test_your_own_panel_config_is_left_alone(site):
    site.conf.write_text("server { location / { proxy_pass http://127.0.0.1:9100; proxy_read_timeout 900s; } }\n")
    before = site.conf.read_text()
    S.panel_site()
    assert site.conf.read_text() == before and not site.calls


def test_the_panel_snippet_differs_from_the_shared_one_only_in_its_timeout():
    def rules(name):
        return [ln.split("#")[0].strip() for ln in (REPO / "nginx/snippets" / name).read_text().splitlines() if ln.split("#")[0].strip()]

    a, b = rules("proxy.conf"), rules("panel_proxy.conf")
    assert set(a) - set(b) == {"proxy_read_timeout 300s;"} and set(b) - set(a) == {"proxy_read_timeout 3600s;"}
