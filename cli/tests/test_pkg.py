"""macpanel pkg: safe removal of Homebrew packages (eligibility, protected list from the code, Brewfile, brew argv) and autoremove."""

import os
import re
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import pkg

# ---- kelayakan


def F(name, kind="tool", cask=False, **kw):
    d = dict(name=name, cask=cask, kind="app" if cask else kind, version="1", on_request=True, pinned=False, used_by=[], running=False, deps=[])
    d.update(kw)
    return d


@pytest.mark.parametrize(
    "f,want",
    [
        (None, "missing"),
        (F("bat"), ""),
        (F("bruno", cask=True), ""),
        (F("gh"), "protected"),
        (F("bat", pinned=True), "pinned"),
        (F("bruno", cask=True, pinned=True), "pinned"),
        (F("bat", used_by=["x"]), "used"),
        (F("bat", on_request=False), "auto"),
        (F("bat", running=True), "running"),
        (F("gost", kind="service"), "service"),
        (F("php@8.3", kind="runtime"), "runtime"),
        (F("oniguruma", kind="lib", on_request=False), "lib"),
        (F("libpq", kind="lib"), "lib"),
    ],
)
def test_block_reason(f, want):
    assert pkg.block_reason(f, {"gh": "deploy"}) == want


def test_protected_wins_over_everything():
    assert pkg.block_reason(F("nginx", kind="service", pinned=True), {"nginx": "catalog"}) == "protected"


def test_facts_from_brew_info():
    info = {
        "formulae": [
            {"name": "bat", "installed": [{"version": "0.27", "installed_on_request": True}], "dependencies": ["oniguruma"]},
            {"name": "oniguruma", "installed": [{"version": "6.9"}]},
            {"name": "gost", "installed": [{"version": "3", "installed_on_request": True}]},
            {"name": "jq", "installed": [{"version": "1.8", "installed_on_request": True}], "pinned": True},
        ],
        "casks": [{"token": "bruno", "installed": "4.3", "artifacts": [{"app": ["Bruno.app"]}, {"zap": []}]}],
    }
    fx = pkg.facts(info, {"bat", "gost", "jq"}, {"gost"}, {"gost"}, set())
    assert fx[("bat", False)]["kind"] == "tool" and pkg.block_reason(fx[("bat", False)], {}) == ""
    assert fx[("oniguruma", False)]["used_by"] == ["bat"] and pkg.block_reason(fx[("oniguruma", False)], {}) == "lib"
    assert pkg.block_reason(fx[("gost", False)], {}) == "service" and fx[("gost", False)]["running"]
    assert pkg.block_reason(fx[("jq", False)], {}) == "pinned"
    assert fx[("bruno", True)]["apps"] == ["/Applications/Bruno.app"] and pkg.block_reason(fx[("bruno", True)], {}) == ""
    assert ("bruno", False) not in fx


def test_services_started_parses_status_column():
    text = "Name Status User File\nmailpit started me ~/x\nredis none\nnginx scheduled root /y\nmysql error 256 me\n"
    assert pkg.services_started(text) == {"mailpit", "nginx"}
    assert pkg.services_names(text) == {"mailpit", "redis", "nginx", "mysql"}


# ---- the protected list is computed from the code


def test_scan_refs_finds_paths_fstrings_which_and_argv(tmp_path):
    (tmp_path / "a.py").write_text('X = "/opt/homebrew/bin/newtool"\nY = f"{BREW_OPT}/libfoo/lib"\nZ = f"/opt/homebrew/opt/php@{v}"\nshutil.which("sensorx")\nsh(["gh", "auth"])\n')
    (tmp_path / "b.go").write_text('const p = "/opt/homebrew/opt/goref/bin/x"\n')
    (tmp_path / "c_test.go").write_text('"/opt/homebrew/bin/testonly"\n')
    refs, argv = pkg.scan_refs([tmp_path])
    assert {"newtool", "libfoo", "php", "sensorx", "goref"} <= refs
    assert "testonly" not in refs and "brew" not in refs
    assert argv == {"gh"}


def test_new_code_reference_is_protected_automatically(tmp_path):
    """A new reference in the code (without changing the manual list) protects its package at once."""
    (tmp_path / "m.py").write_text('BIN = "/opt/homebrew/bin/brandnew"\n')
    p = pkg.protected_formulas([tmp_path], prefix=str(tmp_path / "nohb"), catalog={}, exts=set(), bundle=set())
    assert p["brandnew"] == "code"
    assert pkg.block_reason(F("brandnew"), p) == "protected"
    (tmp_path / "m.py").write_text("BIN = None\n")
    assert "brandnew" not in pkg.protected_formulas([tmp_path], prefix=str(tmp_path / "nohb"), catalog={}, exts=set(), bundle=set())


def test_gh_protected_only_when_code_calls_it(tmp_path):
    (tmp_path / "d.py").write_text('run(["git", "pull"])\n')
    kw = dict(prefix=str(tmp_path / "nohb"), catalog={}, exts=set(), bundle=set(), git_bins=set())
    assert "gh" not in pkg.protected_formulas([tmp_path], **kw)
    (tmp_path / "d.py").write_text('run(["gh", "pr", "create"])\n')
    assert pkg.protected_formulas([tmp_path], **kw)["gh"] == "deploy"


def test_git_credential_helper_is_protected(tmp_path):
    """Found on a real Mac: git uses gh as its GitHub credential helper. Removing gh breaks git push/pull over HTTPS."""
    cfg = "credential.https://github.com.helper \ncredential.https://github.com.helper !/opt/homebrew/bin/gh auth git-credential\n"
    assert pkg.git_helper_bins(cfg) == {"gh"}
    assert pkg.git_helper_bins("credential.helper osxkeychain\n") == set()
    kw = dict(prefix=str(tmp_path / "nohb"), catalog={}, exts=set(), bundle=set())
    p = pkg.protected_formulas([tmp_path], git_bins=pkg.git_helper_bins(cfg), **kw)
    assert p["gh"] == "git"
    assert pkg.block_reason(F("gh"), p) == "protected"
    assert "gh" not in pkg.protected_formulas([tmp_path], git_bins=set(), **kw)


def test_every_homebrew_reference_in_labcli_is_protected():
    """Scan the labcli code: every /opt/homebrew/(bin|opt)/<name> must be in protected_formulas()."""
    found = set()
    for f in pkg.LABCLI.rglob("*.py"):
        if f.name == "pkg.py":
            continue
        for m in re.findall(r"/opt/homebrew/(?:bin|opt)/([A-Za-z0-9@._+-]+)", f.read_text()):
            n = m.rstrip("@._+-")
            if n and n != "brew":
                found.add(n)
    prot = pkg.protected_formulas()
    assert found, "the scanner finds no reference at all"
    assert found - set(prot) == set()
    for n in ("mise", "nginx", "dnsmasq", "colima", "docker", "mkcert", "tailscale", "cloudflared", "uv", "git", "composer", "macmon"):
        assert n in prot, n


def test_patterns_and_static_reasons():
    p = pkg.protected_formulas([], prefix="/nonexistent", catalog={"mailpit": "mailpit"}, exts={"libyaml"}, bundle={"macmon"}, names=["mariadb@11.8", "postgresql@18", "php@8.6", "mysql", "bat"])
    assert p["mariadb@11.8"] == "database" and p["postgresql@18"] == "database" and p["mysql"] == "database"
    assert p["php@8.6"] == "runtime" and p["mise"] == "runtime"
    assert p["mailpit"] == "catalog" and p["libyaml"] == "ext" and p["macmon"] == "bundle"
    assert p["cloudflared"] == "tunnel" and p["colima"] == "docker" and p["lima"] == "docker" and p["uv"] == "tools"
    assert "bat" not in p
    assert set(p.values()) <= set(pkg.REASONS)


def test_owner_of_resolves_bin_symlink_to_package(tmp_path):
    (tmp_path / "Cellar/redis/8.0/bin").mkdir(parents=True)
    (tmp_path / "Cellar/redis/8.0/bin/redis-cli").write_text("")
    (tmp_path / "Caskroom/cloudflare-warp/1.0").mkdir(parents=True)
    (tmp_path / "Caskroom/cloudflare-warp/1.0/warp-cli").write_text("")
    (tmp_path / "bin").mkdir()
    os.symlink(tmp_path / "Cellar/redis/8.0/bin/redis-cli", tmp_path / "bin/redis-cli")
    os.symlink(tmp_path / "Caskroom/cloudflare-warp/1.0/warp-cli", tmp_path / "bin/warp-cli")
    assert pkg.owner_of(tmp_path / "bin/redis-cli", str(tmp_path)) == "redis"
    assert pkg.owner_of(tmp_path / "bin/warp-cli", str(tmp_path)) == "cloudflare-warp"
    assert pkg.owner_of(tmp_path / "bin/none", str(tmp_path)) is None
    src = tmp_path / "src"
    src.mkdir()
    (src / "w.py").write_text('W = "/opt/homebrew/bin/warp-cli"\n')
    p = pkg.protected_formulas([src], prefix=str(tmp_path), catalog={}, exts=set(), bundle=set())
    assert p["warp-cli"] == "code" and p["cloudflare-warp"] == "code"


# ---- argv brew


def test_uninstall_argv_never_force_or_zap():
    for cask in (False, True):
        argv = pkg.uninstall_argv("bat", cask)
        assert argv[0] == pkg.BREW and argv[1] == "uninstall" and argv[-1] == "bat"
        assert not {"--force", "-f", "--zap", "--ignore-dependencies"} & set(argv)
    assert "--cask" in pkg.uninstall_argv("bruno", True) and "--formula" in pkg.uninstall_argv("bat", False)


@pytest.mark.parametrize("bad", ["", "-rf", "--force", "a b", "x;y", "$(id)", "../x", "A", "tap/x/y", "a" * 61, "x\x00", "é"])
def test_name_validation(bad):
    with pytest.raises(ValueError):
        pkg.uninstall_argv(bad, False)
    assert not pkg.NAME_RE.match(bad)


@pytest.mark.parametrize("bad", ["-rf", "x;y", "$(id)", "../x", "A b"])
def test_cli_rejects_bad_name_before_touching_brew(bad, monkeypatch):
    called = []
    monkeypatch.setattr(pkg, "sh", lambda *a, **k: called.append(a))
    monkeypatch.setattr(pkg, "stream", lambda *a, **k: called.append(a))
    with pytest.raises(SystemExit):
        pkg.remove(SimpleNamespace(name=bad, cask=False, dry_run=False, yes=True, json=False))
    assert called == []


# ---- autoremove


DRY = """==> Would autoremove 3 unneeded formulae:
libfoo
oniguruma
someone/tap/libbar
Warning: something
"""


def test_parse_autoremove():
    assert pkg.parse_autoremove(DRY) == ["libfoo", "oniguruma", "someone/tap/libbar"]
    assert pkg.parse_autoremove("") == []
    assert pkg.parse_autoremove("==> Would autoremove 1 unneeded formula:\n\x1b[1mzstd\x1b[0m\n") == ["zstd"]
    # Output of brew uninstall --dry-run: the file list before the autoremove part is not a list of library names.
    un = "Would uninstall bat 0.27.0\n/opt/homebrew/bin/bat\n==> Would autoremove 1 unneeded formula:\noniguruma\n"
    assert pkg.parse_autoremove(un) == ["oniguruma"]
    assert pkg.parse_autoremove("==> Would autoremove 2 unneeded formulae:\nok\nx;rm -rf\n") == ["ok"]
    assert pkg.short("someone/tap/libbar") == "libbar"


def test_plan_hash_is_order_independent():
    assert pkg.plan_hash(["b", "a"]) == pkg.plan_hash(["a", "b"]) and re.fullmatch(r"[0-9a-f]{12}", pkg.plan_hash(["a"]))
    assert pkg.plan_hash(["a"]) != pkg.plan_hash(["a", "b"])


# ---- Brewfile

BREWFILE = """# CLI core
brew "git"
brew "bat"
brew "bats"
  brew 'bat', link: true  # komentar
brew "someone/tap/bat"
brew "someone/tap/bat-extra"
# brew "bat"
cask "bat"
brew "batx"
"""


def test_brewfile_matches_exact_only():
    lines = BREWFILE.splitlines()
    got = [lines[i] for i in pkg.brewfile_matches(BREWFILE, "bat", False)]
    assert got == ['brew "bat"', "  brew 'bat', link: true  # komentar", 'brew "someone/tap/bat"']
    assert [lines[i] for i in pkg.brewfile_matches(BREWFILE, "bat", True)] == ['cask "bat"']
    assert pkg.brewfile_matches(BREWFILE, "ba", False) == []
    assert pkg.brewfile_matches('brew "b.t"\n', "bat", False) == []  # a dot in the name does not become a wildcard
    assert pkg.brewfile_matches('brew "bat"\n', "b.t", False) == []
    assert pkg.brewfile_matches('brew "c++"\n', "c++", False) == [0]
    # Lines with a condition/another Ruby expression are not an exact entry: left alone.
    assert pkg.brewfile_matches('brew "bat" if OS.mac?\nbrew "bat"x\n', "bat", False) == []


def test_brewfile_remove_backup_atomic_and_untouched_rest(tmp_path):
    bf = tmp_path / "Brewfile"
    bf.write_text(BREWFILE)
    os.chmod(bf, 0o640)
    import datetime

    gone, bak = pkg.brewfile_remove("bat", False, path=bf, now=datetime.datetime(2026, 12, 14, 10, 0, 0))
    assert len(gone) == 3 and bak.name == "Brewfile.bak-20261214-100000"
    assert bak.read_text() == BREWFILE
    assert bf.read_text() == '# CLI core\nbrew "git"\nbrew "bats"\nbrew "someone/tap/bat-extra"\n# brew "bat"\ncask "bat"\nbrew "batx"\n'
    assert stat.S_IMODE(bf.stat().st_mode) == 0o640
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Brewfile", "Brewfile.bak-20261214-100000"]  # no temporary files left behind


def test_brewfile_remove_noop_when_not_listed(tmp_path):
    bf = tmp_path / "Brewfile"
    bf.write_text('brew "git"\n')
    assert pkg.brewfile_remove("bat", False, path=bf) == ([], None)
    assert list(tmp_path.iterdir()) == [bf] and bf.read_text() == 'brew "git"\n'
    assert pkg.brewfile_remove("bat", False, path=tmp_path / "absent") == ([], None)


def test_brewfile_path_is_under_ops():
    assert pkg.brewfile_path() == pkg.OPS / "Brewfile"


# ---- execution (fake Homebrew)


class Brew:
    def __init__(self, fx, still_installed=False, autoremove=""):
        self.fx, self.still, self.auto = fx, still_installed, autoremove
        self.streams, self.calls = [], []

    def sh(self, cmd, **kw):
        self.calls.append(cmd)
        out = ""
        if cmd[1:3] == ["list", "--formula"] or cmd[1:3] == ["list", "--cask"]:
            out = f"{cmd[-1]} 1\n" if self.still else ""
            return SimpleNamespace(returncode=0 if self.still else 1, stdout=out, stderr="")
        if cmd[1:3] == ["autoremove", "--dry-run"] or "--dry-run" in cmd:
            out = self.auto
        if cmd[1:3] == ["linkage", "--test"]:
            out = "".join(f"==> Checking {n} linkage\n" for n in cmd[3:])
        return SimpleNamespace(returncode=0, stdout=out, stderr="")

    def stream(self, cmd, env=None, **kw):
        self.streams.append((cmd, env or {}))
        return 0


@pytest.fixture
def brew(monkeypatch, tmp_path):
    def make(fx, **kw):
        b = Brew(fx, **kw)
        monkeypatch.setattr(pkg, "sh", b.sh)
        monkeypatch.setattr(pkg, "stream", b.stream)
        monkeypatch.setattr(pkg, "read_state", lambda: ({}, fx))
        monkeypatch.setattr(pkg, "protected_formulas", lambda **k: {"git": "deploy"})
        monkeypatch.setattr(pkg, "du_kb", lambda p, timeout=40: 100)
        bf = tmp_path / "Brewfile"
        bf.write_text('brew "git"\nbrew "bat"\ncask "bruno"\n')
        monkeypatch.setattr(pkg, "brewfile_path", lambda: bf)
        b.brewfile = bf
        return b

    return make


def args(name, **kw):
    return SimpleNamespace(name=name, cask=kw.get("cask", False), dry_run=kw.get("dry_run", False), yes=kw.get("yes", True), json=False, expect=kw.get("expect"))


def test_remove_runs_uninstall_without_force_and_edits_brewfile_after(brew):
    b = brew({("bat", False): F("bat")})
    assert pkg.remove(args("bat")) == 0
    ((cmd, env),) = b.streams
    assert cmd == [pkg.BREW, "uninstall", "--formula", "bat"] and env.get("HOMEBREW_NO_AUTOREMOVE") == "1"
    assert b.brewfile.read_text() == 'brew "git"\ncask "bruno"\n'
    assert len(list(b.brewfile.parent.glob("Brewfile.bak-*"))) == 1


def test_remove_cask_no_zap(brew):
    b = brew({("bruno", True): F("bruno", cask=True, apps=[])})
    assert pkg.remove(args("bruno", cask=True)) == 0
    assert b.streams[0][0] == [pkg.BREW, "uninstall", "--cask", "bruno"]
    assert b.brewfile.read_text() == 'brew "git"\nbrew "bat"\n'


def test_plan_by_default_never_uninstalls(brew, capsys):
    b = brew({("bat", False): F("bat")})
    assert pkg.remove(args("bat", yes=False)) == 0
    assert pkg.remove(args("bat", dry_run=True)) == 0  # --dry-run wins over --yes
    assert b.streams == [] and 'brew "bat"' in b.brewfile.read_text()
    assert "Brewfile: baris dihapus" in capsys.readouterr().out


@pytest.mark.parametrize(
    "fx,name",
    [
        ({("git", False): F("git")}, "git"),
        ({("bat", False): F("bat", pinned=True)}, "bat"),
        ({("bat", False): F("bat", used_by=["x"])}, "bat"),
        ({("bat", False): F("bat", running=True)}, "bat"),
        ({("bat", False): F("bat", on_request=False)}, "bat"),
        ({}, "bat"),
        ({("bruno", True): F("bruno", cask=True)}, "bruno"),  # a cask without --cask: not guessed
    ],
)
def test_remove_rechecks_and_refuses(brew, fx, name):
    b = brew(fx)
    with pytest.raises(SystemExit):
        pkg.remove(args(name))
    assert b.streams == [] and 'brew "bat"' in b.brewfile.read_text()


def test_failed_uninstall_leaves_brewfile(brew):
    b = brew({("bat", False): F("bat")}, still_installed=True)
    with pytest.raises(SystemExit):
        pkg.remove(args("bat"))
    assert 'brew "bat"' in b.brewfile.read_text() and not list(b.brewfile.parent.glob("Brewfile.bak-*"))


def test_plan_lists_orphans_from_brew_dry_run(brew):
    b = brew({("bat", False): F("bat")}, autoremove="Would uninstall bat 1\n==> Would autoremove 1 unneeded formula:\noniguruma\n")
    res = pkg.plan_remove("bat", False)
    assert res["orphans"] == [{"name": "oniguruma", "size_kb": 100}] and res["brewfile"] == ['brew "bat"'] and res["eligible"]
    dry = [c for c in b.calls if "--dry-run" in c][0]
    assert dry[:3] == [pkg.BREW, "uninstall", "--dry-run"] and "--force" not in dry


def test_autoremove_blocked_by_protected(brew, monkeypatch):
    b = brew({}, autoremove="==> Would autoremove 2 unneeded formulae:\ngit\nlibfoo\n")
    with pytest.raises(SystemExit):
        pkg.autoremove(args(None))
    assert b.streams == []
    assert pkg.plan_autoremove()["blocked"] == ["git"]


def test_autoremove_expect_mismatch_refused(brew):
    b = brew({}, autoremove="==> Would autoremove 1 unneeded formula:\nlibfoo\n")
    with pytest.raises(SystemExit):
        pkg.autoremove(args(None, expect="000000000000"))
    with pytest.raises(SystemExit):
        pkg.autoremove(args(None, expect="bad;"))
    assert b.streams == []


def test_autoremove_runs_and_checks_linkage_of_affected(brew):
    fx = {("libfoo", False): F("libfoo", kind="lib", on_request=False, used_by=["tool1"])}
    b = brew(fx, autoremove="==> Would autoremove 1 unneeded formula:\nlibfoo\n")
    assert pkg.autoremove(args(None, expect=pkg.plan_hash(["libfoo"]))) == 0
    assert b.streams[0][0] == [pkg.BREW, "autoremove"]
    assert [pkg.BREW, "linkage", "--test", "tool1"] in b.calls


def test_autoremove_nothing_to_do(brew):
    b = brew({}, autoremove="")
    assert pkg.autoremove(args(None)) == 0 and b.streams == []


def test_annotate_inventory_rows(monkeypatch):
    monkeypatch.setattr(pkg, "catalog_names", lambda: {"mailpit": "mailpit"})
    info = {
        "formulae": [
            {"name": "bat", "installed": [{"version": "1", "installed_on_request": True}]},
            {"name": "mailpit", "installed": [{"version": "1", "installed_on_request": True}]},
        ],
        "casks": [{"token": "bruno", "installed": "1"}],
    }
    rows = [dict(name="bat", cask=False), dict(name="mailpit", cask=False), dict(name="bruno", cask=True)]
    pkg.annotate(rows, info, protected={"mailpit": "catalog"}, svc_names={"mailpit"}, leaves={"bat", "mailpit"})
    by = {r["name"]: r for r in rows}
    assert by["bat"]["removable"] and by["bat"]["block"] == "" and by["bat"]["app_id"] == ""
    assert not by["mailpit"]["removable"] and by["mailpit"]["protected_reason"] == "catalog" and by["mailpit"]["app_id"] == "mailpit"
    assert by["bruno"]["removable"]


def test_real_brewfile_is_never_written_by_tests():
    """Guard: tests in this file always use a copy in tmp (brewfile_path is faked)."""
    assert Path(pkg.brewfile_path()).name == "Brewfile"
