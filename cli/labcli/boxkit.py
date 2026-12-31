"""What the closed boxes of MacPanel share: the box of a test copy (previewbox.py) and that of a site that is open to the internet (sitebox.py).

A box is a set of rules for sandbox-exec, which macOS keeps for a process and everything it starts, and which cannot be taken off from inside. This module writes the
pieces of such rules, makes the files that the box may use but not replace, and asks macOS who is in a box. It knows nothing about sites or copies.
"""

import ctypes
import os
import shutil
import socket
import stat

from labcli.core import UID, sh

SANDBOX = "/usr/bin/sandbox-exec"
REFUSED = "Operation not permitted"

# Asking one of these to do something is a way out of the box: they do the work in another process, or hand over email. Most of them already fail without the
# services of macOS; this makes it certain.
HELPERS = ("/bin/launchctl", "/usr/bin/osascript", "/usr/bin/open", "/usr/sbin/sendmail", "/usr/sbin/postdrop", "/usr/bin/mail", "/usr/bin/security", "/usr/bin/shortcuts")
# Who a user is. Without it Node fails in os.userInfo(); it does not look up hosts.
NAMES = "com.apple.system.opendirectoryd.libinfo"
# Only with the internet: finding addresses and checking certificates.
LOOKUP = "/private/var/run/mDNSResponder"
TRUST = ("com.apple.trustd", "com.apple.trustd.agent", "com.apple.SystemConfiguration.configd", "com.apple.SystemConfiguration.DNSConfiguration")
TOOLS = (".local/share/mise/installs", ".local/share/uv/python")  # the runtimes in the home folder: programs, no settings
KEYS = (".ssh", "Library/Keychains")  # never for the code of a site, not even to fetch a private package


class Unproven(Exception):
    """The box could not be shown to hold. What should run in it must not run."""


# ---------------------------------------------------------------- the pieces of a rule


def quoted(p):
    s = str(p)
    if not s.isprintable():
        raise Unproven("nama folder memuat karakter yang tidak bisa dipakai")
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def paths(kind, items):
    return "".join(f" ({kind} {quoted(p)})" for p in dict.fromkeys(map(str, items)))


def fixed(folders):
    """What is in these folders may change, but not the folders themselves: nginx, launchd and MacPanel find them by their path, and would follow a link."""
    return f"(deny file-write-create file-write-unlink{paths('literal', folders)})"


def names(items):
    return "".join(f' (global-name "{x}")' for x in items)


# ---------------------------------------------------------------- files and sockets that are made outside


def own_file(f, empty=False):
    """f is a file of its own afterwards: not a link, and not another name of a file elsewhere."""
    if os.path.lexists(f):
        st = f.lstat()
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not empty:
            return
        shutil.rmtree(f) if stat.S_ISDIR(st.st_mode) else f.unlink()
    os.close(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))


def own_folder(d):
    """d is a folder of its own afterwards, for this account only. What stands in its place, such as a link, goes."""
    if os.path.lexists(d) and (d.is_symlink() or not d.is_dir()):
        d.unlink()
    d.mkdir(parents=True, exist_ok=True)
    d.chmod(0o700)


def listener(p):
    """The socket where nginx finds a PHP. It is made here and handed over, so that what runs in the box cannot put another one in its place."""
    p.unlink(missing_ok=True)
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(p))
    p.chmod(0o600)
    s.listen(128)
    s.set_inheritable(True)
    return s


ASK, ANSWER = bytes([1, 9, 0, 0, 0, 0, 0, 0]), bytes([1, 10])  # FCGI_GET_VALUES and the start of its result: PHP-FPM answers it without running a script


def php_answers(p):
    """Whether a PHP-FPM itself answers here. Its socket is there before it is, so a connection alone says nothing."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(1)
            s.connect(str(p))
            s.sendall(ASK)
            return s.recv(8)[:2] == ANSWER
    except OSError:
        return False


# ---------------------------------------------------------------- who is in a box

BY_PATH, QUIET = 1, 0x40000000


def asker():
    f = ctypes.CDLL("/usr/lib/system/libsystem_sandbox.dylib").sandbox_check
    # A C function with a variable number of arguments, which Python before 3.10 calls the wrong way on this processor. The ninth argument is where such a
    # function looks for the first of them; on Intel it is the fourth.
    f.argtypes, f.restype = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, *[ctypes.c_char_p] * 6], ctypes.c_int
    return f


def in_a_box(ask, pid):
    return ask(pid, None, 0, *[None] * 6) == 1


def may_read(ask, pid, path):
    return ask(pid, b"file-read-data", BY_PATH | QUIET, *[os.fsencode(str(path))] * 6) == 0


def pids():
    rows = [x.split() for x in sh(["/bin/ps", "-axo", "pid=,uid="]).stdout.splitlines()]
    return [int(p) for p, u in rows if u == str(UID)]
