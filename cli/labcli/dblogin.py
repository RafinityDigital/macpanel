"""macpanel db login: store the administrator password that a server uses now, after it was changed outside MacPanel.

Nothing on the server changes. The password only comes from stdin, is tried on the server first, and is stored only when the server accepts it. As long as the stored one
still works, nothing is tried, so this command is no way to guess the password of a server that MacPanel can sign in to.
"""

import getpass
import json
import re
import sys

from labcli import dbslow, dbver
from labcli.core import die
from labcli.dbcore import env_value, is_my
from labcli.dbusers import ROOT_KEYS, sql_as, write_root_env
from labcli.firewall import EXIT_BAD_PASSWORD, read_password_stdin

SAME = "Tidak ada yang berubah"

# Refusals that another password does not solve. MySQL and MariaDB only say "locked" and "expired" after the right password.
CLOSED = re.compile(r"no pg_hba\.conf entry|role \"[^\"]*\" (?:does not exist|is not permitted to log in)|is not allowed to connect to this|account is locked", re.I)
EXPIRED = re.compile(r"password has expired|must reset your password|must SET PASSWORD before|--connect-expired-password", re.I)


def stored(eng):
    """Whether the server accepts the stored password. Stops when another password would not help."""
    name = dbver.LABEL[eng]
    try:
        dbslow.ask(eng, "SELECT 1")
    except dbslow.Unread as e:
        if (e.state, e.why) == ("denied", "login"):
            return False
        if e.state == "missing":
            die(f"{name} belum dipasang di Mac ini")
        if e.state == "down":
            die(f"{name} sedang mati. Nyalakan dulu, lalu ulangi")
        if e.why == "none":
            die(f"MacPanel tidak menyimpan kata sandi {name}: mesin ini tidak dipasang lewat MacPanel, atau catatannya hilang. Pulihkan berkas db.env dari backup bila ada. {SAME}")
        if e.why != "rights":  # that one did get in
            die(f"{name} tidak menjawab dengan benar, jadi kata sandinya tidak bisa diperiksa. {SAME}")
    return True


def read_password(name, account, from_stdin):
    if from_stdin or not sys.stdin.isatty():
        return read_password_stdin()
    return getpass.getpass(f"Kata sandi akun {account} di {name} (tidak tampil saat diketik): ")


def refuse(eng, err):
    """Say why the server refused, without its own words: a client may repeat what was typed."""
    name, account = dbver.LABEL[eng], "root" if is_my(eng) else "dev"
    if EXPIRED.search(err):
        die(f"kata sandi ini benar, tetapi masa berlakunya di {name} sudah habis. Ganti dulu di servernya, lalu isi yang baru di sini. {SAME}")
    if CLOSED.search(err):
        die(f"akun {account} tidak boleh masuk ke {name}, apa pun kata sandinya: akunnya tidak ada, dikunci, atau tidak diizinkan dari Mac ini. {SAME}")
    state, why = dbslow.refusal(err)
    if why == "login":
        die(f"{name} menolak kata sandi ini. {SAME}", EXIT_BAD_PASSWORD)
    if state == "down":
        die(f"{name} sedang mati. Nyalakan dulu, lalu ulangi")
    die(f"{name} tidak menjawab dengan benar, jadi kata sandinya tidak bisa diperiksa. {SAME}")


def cmd_login(a):
    eng, name = a.engine, dbver.LABEL[a.engine]
    if stored(eng):
        print(json.dumps(dict(ok=True, engine=eng, saved=False)))
        return
    pw = read_password(name, "root" if is_my(eng) else "dev", a.password_stdin)
    if not pw or "\0" in pw:
        die(f"kata sandinya belum diisi. {SAME}")
    r = sql_as(eng, pw, "SELECT 1")
    if r.returncode:
        refuse(eng, r.stderr or r.stdout)
    if env_value(pw) is None:
        die(f"{name} menerima kata sandi ini, tetapi gabungan tanda kutip dan karakter khususnya tidak bisa disimpan dengan aman. Ganti dulu di servernya, lalu isi yang baru di sini. {SAME}")
    try:
        write_root_env(ROOT_KEYS[eng], pw)
    except OSError as e:
        die(f"db.env tidak bisa ditulis ({e.strerror or e}). {SAME}")
    print(json.dumps(dict(ok=True, engine=eng, saved=True)))
