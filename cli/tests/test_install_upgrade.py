"""install.sh on a Mac that is not empty: an old MacPanel release, or another program on the same port. The sandbox comes from test_install_sh.py."""

import subprocess

import pytest
from test_install_sh import Mac, script

pytestmark = pytest.mark.macos


@pytest.fixture
def mac(tmp_path):
    return Mac(tmp_path)


def git(src, *a):
    subprocess.run(["git", "-C", str(src), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", *a], capture_output=True, check=True)


def test_an_untouched_nginx_file_from_an_older_release_is_updated(mac):
    """A file identical to an old release was never changed by the user: it is replaced. One that the user changed is left alone and named at the end."""
    repo_conf, repo_proxy = mac.src / "nginx/nginx.conf", mac.src / "nginx/snippets/proxy.conf"
    new, snip = repo_conf.read_text(), repo_proxy.read_text()
    repo_conf.write_text(new.replace("__ROOT__/server", "__HOME__/MacPanel/server") + "# rilis lama\n")
    repo_proxy.write_text(snip + "# rilis lama\n")
    git(mac.src, "init", "-q")
    git(mac.src, "add", "nginx")
    git(mac.src, "commit", "-qm", "rilis lama")
    mac.ok()
    conf, proxy = mac.root / "server/nginx/nginx.conf", mac.root / "server/nginx/snippets/proxy.conf"
    conf.write_text(repo_conf.read_text().replace("__HOME__", str(mac.home)))  # what the v0.1.0 installer left behind
    proxy.write_text(proxy.read_text() + "proxy_read_timeout 5s;\n")  # changed by the user
    repo_conf.write_text(new)
    repo_proxy.write_text(snip)
    git(mac.src, "commit", "-qam", "rilis baru")
    out = mac.ok()
    assert conf.read_text() == new.replace("__ROOT__", str(mac.root)) and f"updated {conf}" in out
    assert [p.read_text() for p in conf.parent.glob("nginx.conf.bak.*")][0].endswith("# rilis lama\n"), "the old file must be kept"
    assert "proxy_read_timeout 5s;" in proxy.read_text() and f"You changed {proxy}" in out.split("Steps left for you")[1]


@pytest.mark.parametrize("port", ["80", "443", "9100"])
def test_a_port_held_by_another_program_stops_before_anything_is_installed(mac, port):
    script(mac.prefix / "bin/nc", f'[ "${{@: -1}}" = {port} ]')
    assert mac.run("--yes") == 1
    assert f"port {port} already in use by another program" in mac.out and not mac.root.exists()
    assert not any(c.startswith("brew install") for c in mac.calls())
    assert mac.run("--dry-run") == 0 and f"Ports in use : {port} " in mac.out


def test_ports_held_by_macpanel_itself_do_not_stop_a_rerun(mac):
    mac.ok()
    script(mac.prefix / "bin/nc", "exit 0")
    assert "already in use" not in mac.ok()


def test_a_panel_built_elsewhere_is_put_in_place_without_building(mac):
    """What the update from the panel does: scripts/build.sh ran in another folder, and install.sh only swaps the result in."""
    mac.ok()
    new = mac.tmp / "new"
    (new / "ui/dist").mkdir(parents=True)
    (new / "ui/dist/index.html").write_text("prebuilt")
    for n in ("panel", "fwhelper"):
        script(new / n, 'case "$1" in version) echo "MacPanel v9.0.0";; "user") echo "ci admin";; init-key) exit 3;; esac')
    (mac.stub / "calls").unlink()
    out = mac.ok("--prebuilt", str(new))
    assert "MacPanel v9.0.0 is running." in out and (mac.src / "ui/dist/index.html").read_text() == "prebuilt"
    assert (mac.src / "panel").read_text() == (new / "panel").read_text() and not list(mac.src.glob("*.new"))
    assert not [c for c in mac.calls() if c.startswith(("pnpm", "go "))], "nothing may be downloaded or built between stopping and starting"
    (new / "fwhelper").unlink()
    assert mac.run("--yes", "--prebuilt", str(new)) == 2 and "holds no finished build" in mac.out
