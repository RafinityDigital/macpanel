"""The slow query log that MacPanel lets MySQL write (dbcfg.MYSQL_SLOW): how big it is, and deleting it. It holds real data of the people who use the sites.

Turning the log off leaves the file where it is, and the daily log rotation (cli/logrotate.sh) puts packed parts next to it. Only those are touched, and only when
they are what they look like: a link could lead to any file of this account.
"""

import contextlib
import os
import re
import stat

from labcli.core import die
from labcli.pkg import human_kb

PACKED = re.compile(r"\.[0-9]{8}-[0-9]{6}\.gz\Z")


def _linked(folder):
    return os.path.realpath(folder) != folder


@contextlib.contextmanager
def _open(folder):
    """Everything is done from this folder once it is open, so that nothing can lead to another place in the meantime."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield fd
    finally:
        os.close(fd)


def _whole(st):
    """A file of this account with one name. Emptying one with a second name would empty that other file."""
    return stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and st.st_nlink == 1


def _files(fd, name):
    """({name: bytes} of the log and its packed parts, whether something else has the name of the log)."""
    found, other = {}, False
    for n in sorted(os.listdir(fd)):
        if n == name or (n.startswith(name) and PACKED.match(n, len(name))):
            st = os.stat(n, dir_fd=fd, follow_symlinks=False)
            if _whole(st):
                found[n] = st.st_size
            else:
                other = other or n == name
    return found, other


def size(log):
    """Bytes that clear() would delete. 0 = nothing, or not ours to delete."""
    folder, name = os.path.split(log)
    if not _linked(folder):
        with contextlib.suppress(OSError), _open(folder) as fd:
            found, other = _files(fd, name)
            return 0 if other else sum(found.values())
    return 0


def _empty(fd, name):
    """False when it is another file by now. MySQL can have it open: it appends, so it goes on at the start."""
    f = os.open(name, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    try:
        if not _whole(os.fstat(f)):
            return False
        os.ftruncate(f, 0)
        return True
    finally:
        os.close(f)


def clear(log, sure):
    """`macpanel db slow mysql clear-log`: empties the log and deletes its packed parts. The server is not asked, so this also works when it is stopped or gone."""
    folder, name = os.path.split(log)
    refuse = lambda path: die(f"{path} adalah tautan atau milik akun lain, jadi tidak dihapus dari sini")
    if _linked(folder):
        refuse(folder)
    found = {}
    try:
        with _open(folder) as fd:
            found, other = _files(fd, name)
            if other:
                refuse(log)
            if any(found.values()) and not sure:
                print(f"{log} dan arsipnya ({human_kb(sum(found.values()) / 1024)}) dihapus dan tidak bisa dikembalikan.")
                die("belum dijalankan; ulangi dengan --yes")
            if name in found and not _empty(fd, name):
                refuse(log)
            for n in set(found) - {name}:
                with contextlib.suppress(FileNotFoundError):  # the log rotation keeps only the last five
                    os.unlink(n, dir_fd=fd)
    except FileNotFoundError:
        pass  # MySQL was never installed
    except OSError as e:
        die(f"berkas log query lambat MySQL tidak bisa dihapus: {e.strerror or e}")
    print(f"OK: berkas log query lambat MySQL dihapus ({human_kb(sum(found.values()) / 1024)})")
