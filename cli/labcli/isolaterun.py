"""What other modules need of the isolation of a site.

guarded(): the box for what MacPanel itself runs with code of the site: a step of a deploy, a look at its queue. Whoever starts a program in the folder of a project asks
it first; test_isolate_record.py looks after that. hold_addresses(): the config of a site leads to the PHP that it should have, whoever wrote that config.

Knows the record only, not the commands of isolate.py: deploy.py stands below those.
"""

import re
from pathlib import Path

from labcli import boxbuild, core, isolatebox, launchd
from labcli import isolaterec as rec
from labcli.boxkit import Unproven
from labcli.core import die, sh


def guarded(d, argv, env, files=()):
    """(command, environment) for a program in the folder of a project. For an isolated site that is a box with the internet and without the keys of the owner; for any
    other it stays as it is. SystemExit when that cannot be told. files: programs of MacPanel that the command needs."""
    try:
        name = rec.owner(d)
        if not name:
            return argv, env
        s, box = rec.of(name), isolatebox.folders(name)
        rules = boxbuild.rules(Path(s["dir"]), box / "tmp", s.get("ports", []), f' (with message "{isolatebox.SOFT}:{name}")', [Path(f).resolve() for f in files])
    except rec.Damaged:
        die(rec.DAMAGED)
    except (Unproven, OSError) as e:
        die(str(e))
    return isolatebox.boxed(rules, argv), {**{k: x for k, x in env.items() if k != "SSH_AUTH_SOCK"}, "TMPDIR": str(box.resolve() / "tmp")}


def restart_php(d):
    """After a deploy: the PHP of the isolated site in this folder starts again. None when the site is not isolated, otherwise whether it answers again."""
    name = rec.owner(d)
    if not name:
        return None
    r = sh([core.LABBIN, "isolate", "_php", name])
    print((r.stdout + r.stderr).strip(), flush=True)
    return r.returncode == 0


# ---------------------------------------------------------------- the address

FASTCGI = re.compile(r"(\bfastcgi_pass\s+unix:)\S*/php-fpm-dev-(\d+\.\d+)\.sock")


def pointed(text, name, own):
    """The config of a site with its own PHP in it, or with the one that all sites share."""
    return FASTCGI.sub(lambda m: m[1] + str(isolatebox.sock(name, m[2]) if own else isolatebox.SHARED / f"php-fpm-dev-{m[2]}.sock"), text)


def point(f, name, own):
    """Returns the old text when that changed something. nginx has to load it."""
    old = f.read_text()
    new = pointed(old, name, own)
    if new == old:
        return None
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(new)
    tmp.chmod(f.stat().st_mode & 0o777)
    tmp.replace(f)
    return old


def hold_addresses():
    """Before nginx loads its config: the panel, an editor or a restore may have written the shared PHP into the config of an isolated site, or another version of PHP,
    and a site that came out of a backup may point to a PHP of its own that this Mac does not have. A record that cannot be read changes nothing."""
    try:
        sites = rec.load()["sites"]
    except rec.Damaged:
        return
    own = f"unix:{isolatebox.RUN}/"
    for f in sorted([*core.SITES.glob("*.conf"), *core.SITES.glob("*.conf.disabled")]):
        name = f.name.removesuffix(".disabled").removesuffix(".conf")
        s, text = sites.get(name), f.read_text(errors="replace")
        on = bool(s and s["on"])
        found = FASTCGI.search(text)
        if not found or not (on or own in text):
            continue
        point(f, name, on)
        agent = core.HOME / "Library/LaunchAgents" / f"{launchd.ISOLATED}{name}.plist"
        if on and f.suffix == ".conf" and (found[2] != s.get("php") or not agent.exists()):
            r = sh([core.LABBIN, "isolate", "_php", name])
            if r.returncode:
                print(f"PERINGATAN: PHP situs {name} belum berjalan di dalam kurungannya: " + (r.stderr or r.stdout).strip()[-200:])
