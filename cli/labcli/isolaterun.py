"""What other modules need of the isolation of a site.

guarded(): the box for what MacPanel itself runs with code of the site: a step of a deploy, a look at its queue. Whoever starts a program in the folder of a project asks
it first; test_isolate_record.py looks after that. hold_addresses(): the config of a site leads to the PHP that it should have, whoever wrote that config.

Knows the record only, not the commands of isolate.py: deploy.py stands below those.
"""

import re
from pathlib import Path

from labcli import boxbuild, core, isolatebox, launchd, nginxlinks, previewrec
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
        rules = boxbuild.rules(Path(s["dir"]), box / "tmp", s["ports"], f' (with message "{isolatebox.SOFT}:{name}")', [Path(f).resolve() for f in files])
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
    """The config of a site with its own PHP in it and no way out through a link, or as it is for every other site."""
    text = FASTCGI.sub(lambda m: m[1] + str(isolatebox.sock(name, m[2]) if own else isolatebox.SHARED / f"php-fpm-dev-{m[2]}.sock"), text)
    return nginxlinks.put(text, name, own)


def rewrite(f, old, new):
    if new == old:
        return False
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_text(new)
    tmp.chmod(f.stat().st_mode & 0o777)
    tmp.replace(f)
    return True


def point(f, name, own):
    """Lead the address of a site to its box, or back. True when nginx has to load that."""
    old = f.read_text()
    new = pointed(old, name, own)
    changed = nginxlinks.write(name, new, rec.of(name)["dir"])[0] if own else False
    return rewrite(f, old, new) or changed


def hold_copy(name):
    """The same for a test copy, which has the socket of its PHP in its config from the start. True when nginx has to load that."""
    f = core.SITES / f"{name}.conf"
    old = f.read_text()
    new = nginxlinks.put(old, name, True)
    changed = nginxlinks.write(name, new, previewrec.folder(name))[0]
    return rewrite(f, old, new) or changed


def hold_addresses():
    """Before nginx loads its config: the panel, an editor or a restore may have written the shared PHP into the config of an isolated site, or another version of PHP,
    and a site that came out of a backup may point to a PHP of its own that this Mac does not have. Links in the folders of these sites may be new. A record that
    cannot be read changes nothing."""
    try:
        sites, copies = rec.load()["sites"], previewrec.load()["copies"]
    except (rec.Damaged, previewrec.Damaged):
        return
    own, keep = f"unix:{isolatebox.RUN}/", set()
    for f in sorted([*core.SITES.glob("*.conf"), *core.SITES.glob("*.conf.disabled")]):
        name = f.name.removesuffix(".disabled").removesuffix(".conf")
        s, text = sites.get(name), f.read_text(errors="replace")
        on = bool(s and s["on"])
        try:
            if name in copies and f.suffix == ".conf":
                keep.add(name)
                hold_copy(name)
                continue
            if on:
                keep.add(name)
            if not (on or own in text or nginxlinks.has(text)):
                continue
            point(f, name, on)
        except (Unproven, OSError) as e:
            print(f"PERINGATAN: tautan di folder situs {name} belum dijaga: {e}")
            continue
        found = FASTCGI.search(text)
        agent = core.HOME / "Library/LaunchAgents" / f"{launchd.ISOLATED}{name}.plist"
        if on and found and f.suffix == ".conf" and (found[2] != s.get("php") or not agent.exists()):
            r = sh([core.LABBIN, "isolate", "_php", name])
            if r.returncode:
                print(f"PERINGATAN: PHP situs {name} belum berjalan dalam isolasinya: " + (r.stderr or r.stdout).strip()[-200:])
    nginxlinks.sweep(keep)
