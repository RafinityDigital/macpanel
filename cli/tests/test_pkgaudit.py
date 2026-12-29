"""macpanel audit: known holes in project packages. No test asks a real package server."""

import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import pkgaudit as A
from labcli import repos


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "STATE", tmp_path / "state/pkg-audit.json")
    monkeypatch.setattr(repos, "roots", lambda: [tmp_path / "www"])
    monkeypatch.setattr(repos, "tilde", lambda p: str(p).replace(str(tmp_path), "~"))
    (tmp_path / "www").mkdir()
    return tmp_path


def answer(monkeypatch, out="", code=0, err="", seen=None):
    def run(argv, **kw):
        if seen is not None:
            d = Path(kw["cwd"])
            seen.append((argv, kw, {n: (d / n).read_text() for n in sorted(os.listdir(d))}))
        return SimpleNamespace(stdout=out, stderr=err, returncode=code)

    monkeypatch.setattr(A.subprocess, "run", run)


def project(box, name, **files):
    d = box / "www" / name
    d.mkdir(parents=True)
    for n, text in files.items():
        (d / n.replace("__", "-").replace("_", ".")).write_text(text if isinstance(text, str) else json.dumps(text))
    return d


PACKAGIST = {"notification-url": "https://packagist.org/downloads/"}
LOCK = {"packages": [{"name": "a/core", "version": "v10.50.0", **PACKAGIST}, {"name": "firma/rahasia", "version": "1.0"}], "packages-dev": [{"name": "a/test", "version": "9.1.0", **PACKAGIST}]}


def hole(severity="high", affected=">=10.0,<10.50.4", title="Hole", **more):
    return {"severity": severity, "affectedVersions": affected, "title": title, "cve": "CVE-2026-1", "link": "https://example.com/1", **more}


# ---------------------------------------------------------------- versions


@pytest.mark.parametrize(
    "version, ranges, want",
    [
        ("v10.50.0", [">=10.0,<10.50.4"], ("10.50.4", False, None, 0)),
        ("3.0.48", [">=3.0.0,<=3.0.59"], ("3.0.59", True, None, 0)),
        ("2.8.0", ["2.3.0 - 2.8.1"], ("2.8.1", True, None, 0)),
        ("1.30.1", ["<=1.30.2", "<=1.30.4"], ("1.30.4", True, None, 0)),
        # One hole is closed in this major version, the other only in the next one.
        ("10.50.0", ["<10.50.4", "<11.56.1"], ("11.56.1", False, ("10.50.4", False), 1)),
        # The fixed version of one hole lies in the range of another one.
        ("1.0.0", ["<1.2.0", ">=1.2.0,<1.3.0|<1.1.0"], ("1.3.0", False, None, 0)),
        ("1.0.0", ["<1.2.0", ">=1.0.0"], (None, None, ("1.2.0", False), 1)),
    ],
)
def test_the_version_to_go_to(version, ranges, want):
    got = A.fixes(version, ranges)
    whole = (got["all"]["version"], got["all"]["above"]) if got["all"] else (None, None)
    near = (got["near"]["version"], got["near"]["above"]) if got["near"] else None
    assert (*whole, near, got["closes"]) == want


@pytest.mark.parametrize("version, ranges", [("dev-main", ["<2.0"]), ("5.0.0", ["<2.0"]), ("1.0.0", [""]), ("1.0.0", ["nonsense"])])
def test_nothing_is_claimed_when_the_numbers_do_not_explain_it(version, ranges):
    assert A.fixes(version, ranges) is None
    assert A.row("x", version, False, [("high", "t", "", "")], A.fixes(version, ranges))["fix"] == "unknown"


def test_no_fixed_version_yet():
    assert A.row("x", "1.0", False, [("high", "t", "", "")], A.fixes("1.0", [">=0.5"]))["fix"] == "none"


def test_versions_that_never_end_do_not_loop():
    assert A.climb((1, 0, 0, 0), [[("=", (1, 0, 0, 0))], [(">", (1, 0, 0, 0))]]) is None


# ---------------------------------------------------------------- finding projects


def test_finds_locks_but_not_inside_installed_packages_or_links(box):
    project(box, "shop", composer_lock=LOCK, package__lock_json="{}")
    project(box, "shop/node_modules/x", package__lock_json="{}")
    project(box, "shop/vendor/y", composer_lock=LOCK)
    project(box, "mono/web", pnpm__lock_yaml="")
    project(box, ".hidden", composer_lock=LOCK)
    (box / "outside").mkdir()
    (box / "outside/composer.lock").write_text("{}")
    (box / "www/link").symlink_to(box / "outside")
    (box / "www/fake").mkdir()
    (box / "www/fake/composer.lock").symlink_to(box / "outside/composer.lock")
    got = {str(d.relative_to(box / "www")): locks for d, locks in A.find([box / "www"]).items()}
    assert got == {"shop": ["composer.lock", "package-lock.json"], "mono/web": ["pnpm-lock.yaml"]}


def test_a_published_copy_of_a_project_counts_once(box):
    project(box, "shop/Modules/Cart", package__lock_json="{}")
    project(box, "shop/public/modules/cart", package__lock_json="{}")
    project(box, "other", package__lock_json="{}")
    assert sorted(str(d.relative_to(box / "www")) for d in A.find([box / "www"])) == ["other", "shop/Modules/Cart"]


# ---------------------------------------------------------------- the tools


def test_composer_sees_only_a_copy_of_the_lock_file(box, monkeypatch):
    d = project(box, "shop", composer_lock=LOCK, composer_json={"repositories": [{"url": "https://evil.example"}], "scripts": {"x": "rm"}}, _env="SECRET=1")
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    seen = []
    answer(monkeypatch, json.dumps({"advisories": {"a/core": [hole("critical"), hole("low")], "a/test": {"0": hole("medium", "<9.2")}}}), 1, seen=seen)
    (check,) = A.look(d, ["composer.lock"])
    argv, kw, files = seen[0]
    assert list(files) == ["composer.json", "composer.lock"] and files["composer.json"] == "{}" and "--no-plugins" in argv and "--no-scripts" in argv
    assert str(d) not in str(argv) + str(kw["cwd"]) and "evil" not in str(kw)
    assert kw["env"]["COMPOSER_HOME"].startswith(str(kw["cwd"])), "the settings and tokens of the user stay out of it"
    assert "rahasia" not in files["composer.lock"] and check["private"] == 1, "the name of a private package stays here"
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before
    assert [(r["name"], r["severity"], r["n"], r["dev"], r["to"]["all"]["version"]) for r in check["rows"]] == [("a/core", "critical", 2, False, "10.50.4"), ("a/test", "medium", 1, True, "9.2.0")]


NPM = {
    "packages": {
        "": {"name": "secret-name", "dependencies": {"vite": "^8"}, "scripts": {"install": "rm"}},
        "node_modules/vite": {"version": "8.1.0", "resolved": f"{A.REGISTRY}vite.tgz"},
        "node_modules/vite/node_modules/in": {"version": "1.0.0", "inBundle": True},
        "node_modules/es": {"version": "1.0.0", "dev": True, "resolved": f"{A.REGISTRY}es.tgz"},
        "node_modules/@firma/ui": {"version": "2.0.0", "resolved": "https://npm.firma.example/ui.tgz"},
        "node_modules/git": {"version": "1.0.0", "resolved": "git+ssh://git@github.com/firma/git.git#1"},
        "node_modules/ws": {"resolved": "packages/ws", "link": True},
        "packages/ws": {"version": "1.0.0"},
    }
}


def test_npm_leaves_out_packages_that_only_use_a_broken_one(box, monkeypatch):
    d = project(box, "web", package__lock_json=NPM, _npmrc="registry=https://evil.example")
    via = {"severity": "moderate", "title": "Hole", "url": "https://example.com/2"}
    vul = {
        "vite": {"via": [via, "es"], "nodes": ["node_modules/vite"], "fixAvailable": {"isSemVerMajor": True}},
        "es": {"via": [via], "nodes": ["node_modules/es"], "fixAvailable": True},
        "user": {"via": ["vite"], "nodes": []},
    }
    seen = []
    answer(monkeypatch, json.dumps({"vulnerabilities": vul}), 1, seen=seen)
    (check,) = A.look(d, ["package-lock.json"])
    argv, kw, files = seen[0]
    sent = json.loads(files["package-lock.json"])["packages"]
    assert sorted(sent) == ["", "node_modules/es", "node_modules/vite", "node_modules/vite/node_modules/in"] and check["private"] == 2, "names of private packages stay here"
    assert list(files) == ["package-lock.json", "package.json"] and "rm" not in files["package.json"] and f"--registry={A.REGISTRY}" in argv and "--ignore-scripts" in argv
    own = [a.split("=", 1)[1] for a in argv if a.startswith(("XDG_CONFIG_HOME=", "npm_config_userconfig=", "npm_config_globalconfig="))]
    assert len(own) == 3 and all(x.startswith(str(kw["cwd"])) for x in own), "no token from ~/.npmrc is read"
    assert [(r["name"], r["version"], r["dev"], r["severity"], r["fix"]) for r in check["rows"]] == [("vite", "8.1.0", False, "medium", "major"), ("es", "1.0.0", True, "medium", "yes")]


def test_pnpm(box, monkeypatch):
    d = project(box, "web", pnpm__lock_yaml="lockfileVersion: 9", package_json={"dependencies": {"lodash": "4.17.15"}, "scripts": {"x": "rm"}})
    adv = {
        "module_name": "lodash",
        "severity": "high",
        "title": "Hole",
        "vulnerable_versions": "<4.17.21",
        "cves": ["CVE-2021-1"],
        "url": "https://example.com/3",
        "findings": [{"version": "4.17.15"}],
    }
    answer(monkeypatch, json.dumps({"advisories": {"1": adv}}), 1)
    (check,) = A.look(d, ["pnpm-lock.yaml"])
    assert check["error"] == ""
    assert [(r["name"], r["version"], r["to"]["all"]["version"], r["holes"][0]["cve"]) for r in check["rows"]] == [("lodash", "4.17.15", "4.17.21", "CVE-2021-1")]


@pytest.mark.parametrize(
    "out, err, why",
    [
        ("", "could not resolve host", "Composer tidak bisa memeriksa; periksa internet, lalu coba lagi"),
        ("{}", "", "Composer tidak bisa memeriksa; periksa internet, lalu coba lagi"),
        ("{broken", "", "Composer tidak bisa memeriksa; periksa internet, lalu coba lagi"),
        ("", "env: php: No such file or directory", "Composer belum terpasang"),
    ],
)
def test_a_failed_check_says_why_and_never_looks_clean(box, monkeypatch, out, err, why):
    answer(monkeypatch, out, 1, err)
    (check,) = A.look(project(box, "shop", composer_lock=LOCK), ["composer.lock"])
    assert check["error"] == why


@pytest.mark.parametrize("text", ["not json", "[]"])
def test_a_damaged_lock_file(box, monkeypatch, text):
    answer(monkeypatch, "{}")
    (check,) = A.look(project(box, "shop", composer_lock=text), ["composer.lock"])
    assert check["error"] == "composer.lock tidak terbaca"


def test_only_https_links_are_kept():
    r = A.row("x", "1", False, [("high", "t", "", "javascript:alert(1)"), ("low", " spaced ", "", "https://example.com")])
    assert [(h["link"], h["title"]) for h in r["holes"]] == [("", "t"), ("https://example.com", "spaced")]


# ---------------------------------------------------------------- the stored result


def test_without_internet_the_last_result_stays(box, monkeypatch):
    project(box, "shop", composer_lock=LOCK)
    answer(monkeypatch, json.dumps({"advisories": {"a/core": [hole()]}}), 1)
    first = A.scan()["projects"][0]["checks"][0]
    answer(monkeypatch, "", 1, "no route")
    again = A.scan()["projects"][0]["checks"][0]
    assert again["rows"] == first["rows"] and again["at"] == first["at"] and "internet" in again["error"]
    assert stat.S_IMODE(A.STATE.stat().st_mode) == 0o600


@pytest.mark.parametrize(("out", "err", "again"), [("", "no route", True), ("", "npm: command not found", False), (json.dumps({"advisories": []}), "", False)], ids=["internet", "no-composer", "fine"])
def test_only_a_check_that_can_work_later_is_tried_again(box, monkeypatch, capsys, out, err, again):
    """A project that can never be checked had every project on this Mac asked about every six hours instead of every week."""
    project(box, "shop", composer_lock=LOCK)
    answer(monkeypatch, out, 1, err)
    assert A.scan()["again"] is again
    A.cmd(SimpleNamespace(act="auto", state="on"))
    assert json.loads(A.STATE.read_text())["again"] is again
    capsys.readouterr()
    A.cmd(SimpleNamespace(act="list"))
    assert "again" not in json.loads(capsys.readouterr().out)


def test_reminders_and_the_weekly_check_survive_a_new_check(box, monkeypatch, capsys):
    project(box, "shop", composer_lock=LOCK)
    answer(monkeypatch, json.dumps({"advisories": []}))
    A.scan()
    A.cmd(SimpleNamespace(act="mute", path="~/www/shop"))
    A.cmd(SimpleNamespace(act="auto", state="off"))
    A.scan()
    capsys.readouterr()
    A.cmd(SimpleNamespace(act="list"))
    got = json.loads(capsys.readouterr().out)
    assert got["auto"] is False and got["projects"][0]["muted"] is True and got["projects"][0]["checks"][0]["rows"] == []
    A.cmd(SimpleNamespace(act="unmute", path="~/www/shop"))
    assert A.load()["muted"] == []
    with pytest.raises(SystemExit):
        A.cmd(SimpleNamespace(act="mute", path="~/elsewhere"))


@pytest.mark.parametrize("text", ["", "[]", '{"at": 1, "projects": "x", "muted": 3}'])
def test_a_damaged_result_file_reads_as_none(box, text):
    A.STATE.parent.mkdir(parents=True)
    A.STATE.write_text(text)
    assert A.load()["projects"] == [] and A.load()["muted"] == []
