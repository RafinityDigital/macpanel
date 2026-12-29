"""macpanel mem swap: parsing of top/ps/launchctl and classification of what holds swap, with a fake runner (no real processes)."""

import json

from labcli import memswap

TOP = """Processes: 600 total
PhysMem: 15G used

PID    CMPRS  MEM   COMMAND
1310   401M   478M  mysqld
57697  147M+  695M  Music
442    120M   329M  WindowServer
2001   60M    80M   php-fpm
2002   30M    40M   php-fpm
936    89M    126M  node
799    71M    137M  Siri AI
586    57M    82M   CloudflareWARP
777    1.5G   2G    com.apple.Virtua
58994  75M    90M   panel
0      0B     1G    kernel_task
3333   5M     9M    tiny
"""

PS = """    1     0     0 /sbin/launchd
  442     1    88 /System/Library/PrivateFrameworks/SkyLight.framework/Resources/WindowServer
  586     1     0 /Applications/Cloudflare WARP.app/Contents/Resources/CloudflareWARP
  799     1   501 /System/Applications/Siri AI.app/Contents/MacOS/Siri AI
  929     1   501 /bin/sh
 1310   929   501 /opt/homebrew/opt/mysql@8.4/bin/mysqld
57697     1   501 /System/Applications/Music.app/Contents/MacOS/Music
  936     1   501 /opt/homebrew/bin/node
 2000     1   501 /opt/homebrew/opt/php@8.4/sbin/php-fpm
 2001  2000   501 php-fpm: pool dev
 2002  2000   501 php-fpm: pool dev
  777     1   501 /System/Library/Frameworks/Virtualization.framework/Versions/A/XPCServices/com.apple.Virtualization.VirtualMachine.xpc/Contents/MacOS/com.apple.Virtualization.VirtualMachine
  700     1   501 /opt/homebrew/bin/limactl
58994     1   501 /opt/macpanel/server/panel/panel
 3333     1   501 /usr/local/bin/tiny
"""

LAUNCHCTL = """PID\tStatus\tLabel
929\t0\tsh.brew.mysql@8.4
936\t0\tcom.macminiops.uptime-kuma
2000\t0\thomebrew.mxcl.php@8.4
58994\t0\tcom.macminiops.panel
-\t0\tsh.brew.redis
"""

CAT = [
    dict(id="mysql", label="MySQL 8.4", kind="brew", name="mysql@8.4", ctl=True),
    dict(id="php-8.4", label="PHP-FPM 8.4", kind="brew", name="php@8.4", ctl=True),
    dict(id="redis", label="Redis", kind="brew", name="redis", ctl=True),
    dict(id="uptime-kuma", label="Uptime Kuma", kind="launchd", name="com.macminiops.uptime-kuma", ctl=True),
    dict(id="docker", label="Docker (Colima)", kind="launchd", name="com.macminiops.colima", ctl=True),
    dict(id="panel", label="Panel", kind="launchd", name="com.macminiops.panel", ctl=False),
]


def fake(top=TOP, ps=PS, lc=LAUNCHCTL, swap="total = 2048.00M  used = 1420.50M  free = 627.50M  (encrypted)", level="1", mp="System-wide memory free percentage: 81%"):
    calls = []

    def run(cmd):
        calls.append(cmd)
        prog = cmd[0].rsplit("/", 1)[-1]
        if prog == "top":
            return top
        if prog == "ps":
            return ps
        if prog == "launchctl":
            return lc
        if prog == "sysctl":
            return swap if cmd[-1] == "vm.swapusage" else level
        if prog == "memory_pressure":
            return mp
        raise AssertionError(cmd)

    return run, calls


def by_name(rows):
    return {r.get("service") or r["name"]: r for r in rows}


def test_size_units():
    assert memswap.size_mb("401M") == 401
    assert memswap.size_mb("1.5G") == 1536
    assert memswap.size_mb("512K") == 0.5
    assert memswap.size_mb("147M+") == 147
    assert memswap.size_mb("0B") == 0
    assert memswap.size_mb("N/A") is None and memswap.size_mb("") is None


def test_parse_top_keeps_command_with_spaces_and_skips_header():
    rows = memswap.parse_top(TOP)
    assert (799, 71, 137, "Siri AI") in rows
    assert rows[0][0] == 1310 and len(rows) == 12


def test_report_classifies_and_orders_holders():
    run, calls = fake()
    r = memswap.swap_report(run, CAT)
    assert (r["used_mb"], r["total_mb"], r["level"], r["free_pct"], r["holders_ok"], r["min_mb"]) == (1420.5, 2048.0, "normal", 81, True, 20)
    rows = r["holders"]
    assert len(rows) <= memswap.HOLDERS_MAX
    assert [x["cmprs_mb"] for x in rows] == sorted((x["cmprs_mb"] for x in rows), reverse=True)
    m = by_name(rows)
    # Colima VM: the docker service (the VM is an XPC process whose parent is launchd, recognized by its name + a live limactl)
    assert m["docker"]["kind"] == "service" and m["docker"]["restart"] is True and rows[0]["service"] == "docker"
    # mysqld under mysqld_safe (the launchd PID) -> mysql
    assert m["mysql"]["kind"] == "service" and m["mysql"]["label"] == "MySQL 8.4"
    # PHP-FPM workers are added up into one service row (the old homebrew.mxcl.* labels are recognized too)
    assert m["php-8.4"]["cmprs_mb"] == 90 and m["php-8.4"]["procs"] == 2 and sorted(m["php-8.4"]["pids"]) == [2001, 2002]
    assert m["uptime-kuma"]["kind"] == "service"
    # panel: a service, but it cannot be restarted from within itself
    assert m["panel"]["kind"] == "service" and m["panel"]["restart"] is False
    assert m["Music"]["kind"] == "app" and m["Siri AI"]["kind"] == "app"
    assert m["WindowServer"]["kind"] == "system"
    assert len(rows) == memswap.HOLDERS_MAX and "Cloudflare WARP" not in m, "at most 8 rows: the smallest ones should be cut off"
    names = {x.get("service") or x["name"] for x in rows}
    assert "tiny" not in names and "kernel_task" not in names, "below 20 MB nothing should be shown"
    assert all(c[0] != "/usr/bin/sudo" for c in calls)


def test_vm_without_colima_is_not_called_docker():
    ps = "\n".join(ln for ln in PS.splitlines() if "limactl" not in ln)
    run, _ = fake(ps=ps)
    rows = memswap.swap_report(run, CAT)["holders"]
    vm = next(x for x in rows if x["pid"] == 777)
    assert vm["kind"] == "system" and "service" not in vm


def test_root_and_system_users():
    procs = {5: (1, 0, "/usr/sbin/somedaemon"), 6: (1, 0, "/opt/vendor/agent"), 7: (1, 205, "/opt/x/y"), 8: (1, 501, "/System/Library/CoreServices/Dock.app/Contents/MacOS/Dock")}
    k = lambda pid: memswap.classify(pid, "x", procs, {}, {}, False)["kind"]
    assert (k(5), k(6), k(7), k(8)) == ("system", "daemon", "system", "system")
    assert memswap.classify(0, "kernel_task", {}, {}, {}, False)["kind"] == "system"
    assert memswap.classify(99, "gone", {}, {}, {}, False) == dict(kind="app", name="gone")


def test_top_unreadable_is_not_an_empty_list():
    run, _ = fake(top="")
    r = memswap.swap_report(run, CAT)
    assert r["holders_ok"] is False and r["holders"] == []


def test_unreadable_numbers_are_none():
    run, _ = fake(swap="", level="", mp="")
    r = memswap.swap_report(run, CAT)
    assert (r["used_mb"], r["total_mb"], r["level"], r["free_pct"]) == (None, None, None, None)


def test_cli_mem_swap_prints_json(monkeypatch, capsys):
    from argparse import Namespace

    from labcli import clean

    monkeypatch.setattr(memswap, "swap_report", lambda: dict(used_mb=1.0, holders=[]))
    assert clean.mem_cmd(Namespace(mact="swap")) is None
    assert json.loads(capsys.readouterr().out)["used_mb"] == 1.0
