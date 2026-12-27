"""Updates of Docker apps: what is offered, what is refused, and what an interrupted one leaves. The real run is in test_dockerupdate_real.py."""

import json
import types

import pytest
from labcli import dockerapps as da
from labcli import dockerupdate as du

GIT = dict(id="app", name="App", kind="git", dir="app", repo="https://github.com/a/app.git", tag_re=r"^v\d+\.\d+\.\d+$", branch="main", verified=True)
IMG = dict(id="img", name="Img", kind="image", dir="img", tags=["1.10.0", "1.9.0"], verified=True)
tags = lambda *t: [dict(ref=x, kind="tag") for x in t] + [dict(ref="main", kind="branch")]


@pytest.mark.parametrize(
    "m, cur, refs, want",
    [
        (GIT, "v0.9.6", tags("v0.10.0", "v0.9.6"), "v0.10.0"),
        (GIT, "v0.9.6", tags("v0.9.6", "v0.9.5"), ""),
        (GIT, "v0.9.6", tags("v0.9.5"), ""),  # the release was withdrawn: never go down
        (GIT, "main", tags("v0.9.6"), ""),
        (GIT, "", tags("v0.9.6"), ""),
        (GIT, "v0.9.6", tags(), ""),
        (IMG, "1.9.0", tags("1.10.0", "1.9.0"), "1.10.0"),
        (IMG, "1.8.0", tags("1.10.0", "1.9.0"), "1.10.0"),  # no longer in the catalog
        (IMG, "1.10.0", tags("1.10.0", "1.9.0"), ""),
    ],
)
def test_which_version_is_offered(m, cur, refs, want):
    assert du.newest(m, cur, refs) == want


@pytest.fixture
def w(tmp_path, monkeypatch):
    x = types.SimpleNamespace(apps={m["id"]: dict(m) for m in (GIT, IMG)}, www=tmp_path / "www", refs=tags("v0.10.0"), down=False)
    monkeypatch.setattr(da, "www", lambda: x.www)
    monkeypatch.setattr(da, "manifests", lambda: x.apps)
    monkeypatch.setattr(du, "DIR", tmp_path / "copies")

    def refs(m):
        if x.down and m["kind"] == "git":
            raise SystemExit(1)
        return x.refs if m["kind"] == "git" else tags(*m["tags"])

    monkeypatch.setattr(da, "refs", refs)

    def install(i, ref, state="installed", **kw):
        d = x.www / i
        d.mkdir(parents=True, exist_ok=True)
        (d / "docker-compose.yml").write_text("services: {}\n")
        da.write_marker(d, id=i, ref=ref, state=state, **kw)
        return d

    x.install = install
    x.apply = lambda t, **kw: du.apply(types.SimpleNamespace(**{"dry_run": False, "allow_major": False, **kw}), t)
    return x


def test_only_installed_apps_are_listed_and_docker_may_be_off(w):
    assert du.items() == ([], [])
    w.install("app", "v0.9.6")
    w.install("img", "1.9.0", state="removed")
    rows, errors = du.items()
    assert not errors and [(r["name"], r["from"], r["to"], r["target"], r["major"], r["homepage"]) for r in rows] == [
        ("app", "v0.9.6", "v0.10.0", "docker:app", True, "https://github.com/a/app/releases")
    ]
    w.install("img", "1.9.0")
    w.down = True
    rows, errors = du.items()
    assert [r["name"] for r in rows] == ["img"] and errors == ["docker:app"], "one unreachable repository does not hide the others"


def test_an_app_from_an_unverified_source_is_shown_without_a_button(w):
    w.apps["img"]["verified"] = False
    w.install("img", "1.9.0")
    assert [(r["upgradable"], r["note"]) for r in du.items()[0]] == [(False, "manual")]
    with pytest.raises(SystemExit):
        w.apply("img")


def test_refusals_change_nothing(w, monkeypatch, capsys):
    monkeypatch.setattr(da.dkr, "need_running", lambda: pytest.fail("went on"))
    for t in ("app", "nope"):
        with pytest.raises(SystemExit):
            w.apply(t)
    w.install("app", "v0.9.6")
    with pytest.raises(SystemExit):
        w.apply("app")
    assert "--allow-major" in capsys.readouterr().err
    w.apply("app", allow_major=True, dry_run=True)
    w.install("app", "v0.10.0")
    w.apply("app")
    assert "sudah versi terbaru" in capsys.readouterr().out and not du.DIR.exists()


def test_an_interrupted_update_is_taken_back_first(w, monkeypatch, capsys):
    d = w.install("img", "1.9.0", updating="img-20260101-000000")
    monkeypatch.setattr(da.dkr, "need_running", lambda: None)
    with pytest.raises(SystemExit):  # the copies are gone: refuse, do not go on without them
        w.apply("img")
    assert "tidak terbaca" in capsys.readouterr().err
    box = du.DIR / "img-20260101-000000"
    box.mkdir(parents=True)
    (box / "file-0").write_text("old\n")
    (box / "journal.json").write_text(json.dumps(dict(box=box.name, ref="1.9.0", up=True, commit="", files={"docker-compose.yml": "file-0"}, images={}, volumes={}, dirs={}, stopped=False)))
    du.leftover(w.apps["img"], d)
    assert (d / "docker-compose.yml").read_text() == "old\n" and not da.marker(d)["updating"]
    da.write_marker(d, updating="../../x")
    with pytest.raises(SystemExit):
        du.leftover(w.apps["img"], d)
