"""The box for what MacPanel itself runs with code of an isolated site: a step of a deploy, a look at its queue. Whoever starts a program in the folder of a project asks
guarded() first; test_isolate_doors.py looks after that.

Knows the record only, not the commands of isolate.py: deploy.py stands below those.
"""

from pathlib import Path

from labcli import boxbuild, core, isolatebox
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
