"""Lists and limits that are written twice, in the panel (Go, UI) and in lab (Python, bash), must be the same. The panel refuses first and lab refuses again,
so a difference of one name or one number means an action that looks accepted and then fails, or one that only one of the two doors lets through.
History: site names of 31-40 characters were accepted by the panel but refused by `macpanel deploy` and `macpanel public`.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from labcli import apache, core, firewall, nginx, projects, tun, waf

REPO = Path(__file__).resolve().parents[2]


def source(path, pattern):
    m = re.search(pattern, (REPO / path).read_text(), re.S)
    assert m, f"{path}: pola {pattern!r} tidak ditemukan lagi; sesuaikan tes ini, jangan dihapus"
    return m.group(1)


def names(path, pattern):
    return set(re.findall(r'"([a-z0-9-]+)"', source(path, pattern)))


def ports(path, pattern):
    return {int(n) for n in re.findall(r"\b(\d{2,5})\b", source(path, pattern))}


def test_protected_and_reserved_site_names():
    protected = names("internal/core/runner.go", r"var ProtectedSites = map\[string\]bool\{(.*?)\}")
    reserved = names("internal/sites/install.go", r"var ReservedNames = map\[string\]bool\{(.*?)\}")
    assert protected == core.PROTECTED
    assert protected | reserved == projects.RESERVED


def test_firewall_guards_the_same_ports():
    helper = "internal/fwhelper/fwhelper.go"
    assert ports(helper, r"ProtectedAny\s*=\s*map\[int\]string\{(\d+):") == set(firewall.PROTECTED)
    assert ports(helper, r"ProtectedNone = map\[int\]string\{(.*?)\n\t\}") == set(firewall.PROTECTED_NONE)
    assert int(source(helper, r"\nconst Version = (\d+)")) == firewall.HELPER_VERSION


def test_the_panel_judges_the_all_apps_service_by_the_same_times():
    assert int(source("internal/warp/tun.go", r"const tunSilent = (\d+) \* time\.Second")) == tun.STALE_S
    assert int(source("internal/warp/outage.go", r"const tunSetupMax = (\d+) \* time\.Minute")) * 60 == tun.SETUP_S


def test_the_address_of_the_home_lasts_as_long_for_the_panel():
    assert source("internal/core/guard.go", r"const homeLasts = int64\((.*?) / time\.Second\)") == "time.Hour" and waf.HOME_LASTS == 3600


def test_git_address_rules():
    from labcli import gitrepo

    go = "internal/sites/source.go"
    host = source(go, r"const gitHost = `(.*?)`")
    assert host == gitrepo.HOST and source("internal/deploy/source.go", r"var gitHostRE = regexp\.MustCompile\(`\^(.*?)\$`\)") == gitrepo.HOST
    joined = lambda name: source(go, rf"var {name} = regexp\.MustCompile\(`\^(.*?)\$`\)").replace("` + gitHost + `", host)
    assert joined("gitHTTPS") == gitrepo.HTTPS_RE.pattern and joined("gitSSH") == gitrepo.SSH_RE.pattern
    assert joined("gitBranch") == gitrepo.BRANCH_RE.pattern
    # The browser checks too, so a token in the address never leaves it. Its patterns also capture the path, hence the extra group.
    ts = "ui/src/features/sites/source.ts"
    assert source(ts, r'const HOST = "(.*?)";') == host
    ui = lambda name: source(ts, rf"const {name} = new RegExp\(`\^(.*?)\$`\)").replace("${HOST}", host)
    assert ui("HTTPS") == gitrepo.HTTPS_RE.pattern.replace("?/[", "?/([") + ")"
    assert ui("SSH") == gitrepo.SSH_RE.pattern.replace("):[", "):([") + ")"
    assert source(ts, r"const SECRET = /(.*?)/i;").replace(r"\/", "/") == source(go, r"var gitSecret = regexp\.MustCompile\(`\(\?i\)(.*?)`\)")


def test_project_folder_rules():
    from labcli import siteroots

    listed = lambda name: tuple(re.findall(r'"([^"]+)"', source("internal/sites/env.go", rf"var {name} = \[\]string\{{(.*?)\}}")))
    assert listed("webDirs") == siteroots.WEB_DIRS and listed("projectMarks") == siteroots.MARKS


def test_the_record_of_the_isolated_sites():
    go = "internal/core/isolate.go"
    # Asked in a program of its own: the tests themselves work with other folders.
    ask = "from labcli import core, isolatebox, isolaterec as r; print(isolatebox.RUN, r.file().relative_to(core.ROOT), r.VERSION, *r.KINDS)"
    run, file, version, *kinds = subprocess.run([sys.executable, "-c", ask], cwd=REPO / "cli", capture_output=True, text=True, check=True).stdout.split()
    assert source(go, r'const BoxSockets = "([^"]+)/"') == run
    assert re.findall(r'"([^"]+)"', source(go, r"var BoxKinds = \[\]string\{(.*?)\}")) == kinds
    assert source(go, r"const boxVersion = (\d+)") == version
    assert source(go, r'filepath\.Join\(a\.Root, "(server/[^"]+\.json)"\)') == file
    assert source(go, r'filepath\.Join\(a\.Root, "server/isolate", name, "([^"]+)"\)') in (REPO / "cli/labcli/isolate.py").read_text()


def test_the_file_that_marks_an_app_project():
    from labcli import projects

    assert source("internal/sites/env.go", r'const appMark = "([^"]+)"') == projects.META


def test_the_limit_for_slow_queries():
    from labcli import dbcfg

    go, ok = "internal/databases/config.go", dbcfg.MYSQL_KEYS["long_query_time"][0]
    shape = re.compile(source(go, r"mySeconds = regexp\.MustCompile\(`\^(.*?)\$`\)"))
    least, most = (float(source(go, rf"mySeconds\.MatchString\(s\) && err == nil && {part}")) for part in (r"n >= ([\d.]+)", r"n >= [\d.]+ && n <= ([\d.]+)"))
    for s in ("0", "0.0", "0.1", "00.1", "0.5", "1", "9.9", "59.9", "60", "60.0", "60.1", "61", "100", "0.05", ".5", "1.", "-1", "a", ""):
        assert bool(ok(s)) == bool(shape.fullmatch(s) and least <= float(s) <= most), s


def test_replaced_folder_names():
    from labcli import sitesrc

    assert source("internal/sites/source.go", r"var replacedRE = regexp\.MustCompile\(`\^(.*?)\$`\)") == sitesrc.NAME.pattern.replace(r"(\d{8}-\d{6})", r"\d{8}-\d{6}")


def test_deploy_steps_and_limit(tmp_path, monkeypatch):
    """A step that `lab` offers but the panel does not know shows up on screen, then gets refused when it is run."""
    from labcli import deploy

    offered = set(re.findall(r'\(\s*"([a-z_]+)",\s*f?"', re.search(r"\ndef available\(.*?\n\n\n", (REPO / "cli/labcli/deploy.py").read_text(), re.S)[0]))
    known = names_us("internal/deploy/deploy.go", r"var deploySteps = map\[string\]bool\{(.*?)\}")
    assert offered == known and len(offered) > 15
    limit = {
        int(source("internal/deploy/deploy.go", r"const maxSteps = (\d+)")),
        int(source("ui/src/pages/Webhook.tsx", r"export const MAX_STEPS = (\d+);")),
        int(source("internal/deploy/deploy.go", r'"pilih 1-(\d+) langkah"')),
        int(source("cli/labcli/deployrun.py", r'die\("pilih 1-(\d+) langkah"\)')),
        *(int(source(f"ui/src/i18n/locales/parts/manage.{x}.ts", r'"manage\.dp\.max": "\D*(\d+)')) for x in ("id", "en")),
    }
    assert limit == {deploy.MAX_STEPS}


def names_us(path, pattern):
    return set(re.findall(r'"([a-z_]+)"', source(path, pattern)))


SITE = r"[a-z0-9]([a-z0-9-]{0,38}[a-z0-9])?"
NEW = r"[a-z0-9]([a-z0-9-]{0,28}[a-z0-9])?"


@pytest.mark.parametrize(
    "path,pattern,want",
    [
        ("internal/core/runner.go", r"var SiteRE = regexp\.MustCompile\(`\^(.*?)\$`\)", SITE),
        ("internal/sites/access.go", r"var aliasLabel = regexp\.MustCompile\(`\^(.*?)\$`\)", SITE),
        ("cli/addsite.sh", r"valid_name\(\) \{ \[\[ \"\$1\" =~ \^(.*?)\$ \]\]", SITE),
        ("internal/sites/install.go", r"var newSiteRE = regexp\.MustCompile\(`\^(.*?)\$`\)", NEW),
        ("ui/src/pages/Installer.tsx", r'const NAME = "(.*?)";', NEW),
    ],
)
def test_site_name_rules(path, pattern, want):
    assert source(path, pattern).replace(r"\\-", "-") == want  # the `pattern` attribute in browsers wants the hyphen escaped


def test_site_name_rules_in_lab():
    assert nginx.LABEL == SITE and apache.NAME_RE.pattern == f"^{SITE}\\Z"
    assert projects.new_name.__defaults__[1] == NEW
    for ok in ("toko", "a", "my-site", "a1", "x" * 40):
        assert re.fullmatch(nginx.LABEL, ok), ok
    for bad in ("", "-a", "a-", "UP", "a_b", "a.b", "a b", "x" * 41, "../etc", "a;b", "toko\n"):
        assert not re.fullmatch(nginx.LABEL, bad), bad
