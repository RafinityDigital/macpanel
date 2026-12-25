"""Packages from third-party taps (`owner/tap/name`): `brew leaves`, `brew outdated` and dependencies write the FULL name, while `brew info`,
`brew list --versions` and the panel use the short name. One Cellar rack holds only one formula per short name, so the short name is enough to point to it.
It really happened: the tool `flock` from a tap showed up as a "library" that could not be removed."""

import json
from types import SimpleNamespace

import pytest
import test_update_apply as tua
from labcli import pkg, update
from labcli import updatecheck as uc

env = tua.env
fake = tua.fake
args = tua.args

FULL = "acme/tools/flock"


def formula(name, full, version, *, deps=(), tap="homebrew/core", on_request=True):
    return dict(
        name=name,
        full_name=full,
        tap=tap,
        dependencies=list(deps),
        versions={"stable": "0.5.0"},
        outdated=True,
        desc="",
        homepage="https://contoh.example/x",
        linked_keg=version,
        installed=[dict(version=version, installed_on_request=on_request, runtime_dependencies=[dict(full_name=d) for d in deps])],
    )


INFO = dict(
    formulae=[
        formula("flock", FULL, "0.4.0", tap="acme/tools", deps=["acme/tools/libkunci"]),
        formula("libkunci", "acme/tools/libkunci", "1.0", tap="acme/tools", on_request=False),
        formula("wget", "wget", "1.24"),
    ],
    casks=[],
)
OUT = dict(formulae=[dict(name=FULL, installed_versions=["0.4.0"], current_version="0.5.0"), dict(name="wget", installed_versions=["1.24"], current_version="1.25")], casks=[])


def sh(cmd, **kw):
    c = [str(x) for x in cmd]
    text = {
        ("info", "--json=v2"): json.dumps(INFO),
        ("outdated", "--json=v2"): json.dumps(OUT),
        ("leaves",): f"{FULL}\nwget\n",
        ("services", "list"): "Name Status User File\n",
        ("list", "--pinned"): "",
    }
    return SimpleNamespace(returncode=0, stderr="", stdout=next((v for k, v in text.items() if tuple(c[1 : 1 + len(k)]) == k), ""))


@pytest.fixture
def brew(monkeypatch):
    update._GRAPH.clear()
    monkeypatch.setattr(update, "sh", sh)
    monkeypatch.setattr(pkg, "sh", sh)
    monkeypatch.setattr(update, "brew_versions", lambda: {"flock": "0.4.0", "libkunci": "1.0", "wget": "1.24"})
    monkeypatch.setattr(pkg, "protected_formulas", lambda **kw: {})
    yield
    update._GRAPH.clear()


def test_update_row_uses_the_short_name_and_is_a_tool(brew):
    rows = {i["name"]: i for i in update.collect_brew()[0]}
    assert set(rows) == {"flock", "wget"}
    r = rows["flock"]
    assert (r["kind"], r["target"], r["from"], r["to"], r["upgradable"]) == ("tool", "flock", "0.4.0", "0.5.0", True)
    assert r["homepage"] == "https://contoh.example/x", "the graph data (short name) must be found"


def test_plan_of_a_tap_formula_includes_its_tap_dependency(brew):
    g = update.brew_graph()
    assert g["used_by"]["libkunci"] == {"flock"} and "libkunci" in g["deps_all"]["flock"]


def test_inventory_and_removal_treat_it_as_a_tool(brew, capsys):
    update.inventory(SimpleNamespace(json=True))
    rows = {i["name"]: i for i in json.loads(capsys.readouterr().out)["items"]}
    assert (rows["flock"]["kind"], rows["flock"]["removable"], rows["flock"]["block"]) == ("tool", True, "")
    assert rows["libkunci"]["kind"] == "lib" and rows["libkunci"]["used_by"] == ["flock"]
    _info, fx = pkg.read_state()
    assert fx[("flock", False)]["kind"] == "tool" and fx[("libkunci", False)]["used_by"] == ["flock"]


def test_apply_upgrades_it_instead_of_claiming_it_is_current(fake, monkeypatch, capsys):
    row = dict(kind="tool", source="homebrew", name="flock", pinned=False, major=False, upgradable=True, target="flock", note="", **{"from": "0.4.0", "to": "0.4.1"})
    rows = uc.brew_items(dict(formulae=[dict(name=FULL, installed_versions=["0.4.0"], current_version="0.4.1")]), set(), set(), {"flock"})
    assert rows[0] | row == rows[0]
    monkeypatch.setattr(update, "collect_brew", lambda: (rows, set()))
    fake.versions.update(flock="0.4.0")
    fake.to.update(flock="0.4.1")
    update.apply(args("flock"))
    out = capsys.readouterr().out
    assert "sudah versi terbaru" not in out and fake.versions["flock"] == "0.4.1"
    # brew takes a short name that a cask also has for the cask ("Cask 'flock-app' is not installed") unless its kind is given.
    ups = [c for c in fake.raw if c[1:2] in (["upgrade"], ["reinstall"])]
    assert ups and all("--formula" in c for c in ups)


def test_outdated_names_are_short(monkeypatch):
    monkeypatch.setattr(update, "sh", sh)
    assert update.outdated_names() == {"flock", "wget"}, "after the upgrade, targets that are still outdated must be recognized"
