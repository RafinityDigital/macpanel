"""The box for what has to reach the internet while it runs code of a project: installing packages, building, migrations. A test copy uses it (previewbox.py), and so
does a deploy of an isolated site (isolate.py).

The code can write to nothing but the folder of the project and the caches of the package managers. In the home folder it can read those caches, the runtimes and the
settings of the package managers, which may hold a token for private packages. The rest of the home folder, the other sites and what MacPanel keeps are closed.
"""

from labcli import boxkit, core, dbcore
from labcli.boxkit import HELPERS, KEYS, TOOLS
from labcli.core import UID

# What a package manager and a build keep outside the project
CACHES = ("Library/Caches", "Library/pnpm", ".local/share/pnpm", ".local/state", ".cache", ".npm", ".composer", "go/pkg")
PNPM_LOCKS = f"/private/tmp/pnpm-store-operation-locks-{UID}"  # pnpm does not look at TMPDIR for these
# What they read there. A token for private packages is in one of these.
SETTINGS = (".local/share/mise", ".config/mise", ".tool-versions", ".npmrc", ".yarnrc", ".yarnrc.yml", ".config/pnpm", "Library/Preferences/pnpm", ".config/composer", ".gitconfig", ".config/git")
SETTINGS += ("Library/Application Support/go", ".config/go", ".config/pip", "Library/Application Support/pip", ".config/uv", ".CFUserTextEncoding", "Library/Preferences/.GlobalPreferences.plist")
CLOSED = (22, 80, 443, 3306, 3307, 5432, 6379, 9100, 9101)  # on this Mac: the panel, the other sites, their databases and their cache


def rules(own, tmp, ports=(), mark="", files=()):
    """own: the project. tmp: a temporary folder of its own. ports: of its own database, which a migration needs. mark: a (with message ...) for the log of macOS.
    files: programs of MacPanel that run with the code of the project."""
    own, tmp, home, root = own.resolve(), tmp.resolve(), core.HOME.resolve(), core.ROOT.resolve()
    ours = [own, tmp, *((home / x).resolve() for x in (*CACHES, *TOOLS, *SETTINGS))]
    closed = [p for p in dict.fromkeys((*CLOSED, *(x["port"] for x in dbcore.ENG.values()))) if p not in ports]
    out = [
        "(version 1)",
        "(allow default)",
        "(deny job-creation) (deny appleevent-send)",
        f"(deny process-exec{boxkit.paths('literal', HELPERS)}{mark})",
        "(deny signal) (allow signal (target same-sandbox))",
        f"(deny file-write*{mark})",
        f"(allow file-write*{boxkit.paths('subpath', [own, tmp, '/dev', *((home / x).resolve() for x in CACHES), PNPM_LOCKS])})",
        boxkit.fixed([own, tmp]),
        f"(deny file-write*{boxkit.paths('subpath', [own / '.git'])}{mark})",
        f"(deny file-read*{boxkit.paths('subpath', [home, root, '/Volumes'])}{mark})",
        f"(allow file-read-metadata{boxkit.paths('literal', [p for d in (*ours, *files) for p in d.parents])})",
        f"(allow file-read*{boxkit.paths('subpath', ours)}{boxkit.paths('literal', files)})",
        f"(deny file-read*{boxkit.paths('subpath', [*((home / x).resolve() for x in KEYS), (home / '.config/macminiops').resolve()])}{mark})",
        "(deny network-outbound" + "".join(f' (remote ip "localhost:{p}")' for p in closed) + f"{boxkit.paths('subpath', ['/private/tmp', '/opt/homebrew/var'])}{mark})",
        f"(allow network*{boxkit.paths('subpath', [own, tmp])})",
    ]
    return "\n".join(out) + "\n"
