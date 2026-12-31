"""macpanel isolate: keep a site in a closed box of its own (isolatebox.py), so that somebody who breaks into it gets no further than the site.

Everything that runs code from the folder of the site goes in: launchd starts `macpanel isolate _serve <site>` for its PHP, and puts `macpanel isolate _exec <site>`
in front of its app, its workers and its schedules (taskhist.wrapped). Both read the record, prove that the box holds, and only then become the program. Whatever
cannot be read or proven ends them, so that a site is rather not served than served in an open box.

A site keeps its box after its public address is closed: what somebody left behind in its folder would run again. Only `macpanel isolate off` takes it away.
"""

import contextlib
import json
import os
import plistlib
import re
import shutil
import signal
import socket
import sys
import time
from pathlib import Path

from labcli import (
    apache,
    appenv,
    boxkit,
    core,
    deploy,
    detect,
    install,
    isolatebox,
    isolatelog,
    isolaterun,
    launchd,
    nginx,
    nginxlinks,
    pgdoor,
    phpenv,
    previewenv,
    previewrec,
    projects,
    redis,
    siteroots,
    undo,
    worker,
)
from labcli import isolaterec as rec
from labcli.boxkit import SANDBOX, Unproven
from labcli.core import MISE, UID, die, sh, tail_file
from labcli.isolaterun import guarded
from labcli.previewbox import unwrapped

KIND = "isolate"  # of the LaunchAgent with the PHP of a site: com.lab.isolate.<site>
PHP_SECS, APP_SECS = 20, 60
MAIL_PORT = 1025  # Mailpit
MY_SOCKET = "/private/tmp/mysql.sock"  # where PHP looks for the server when a site says "localhost"
KEEP_LOG = 200_000
WHY_NOT = {
    "missing": "situs ini tidak ada",
    "system": "situs sistem tidak bisa diisolasi",
    "copy": "salinan uji sudah terpisah dari berkas lain di Mac ini",
    "static": "situs statis tidak menjalankan program, jadi tidak perlu diisolasi",
    "apache": "situs Apache belum bisa diisolasi",
    "foreign": "aplikasi situs ini tidak dijalankan oleh MacPanel, jadi tidak bisa diisolasi",
    "disk": "folder situs ini ada di disk eksternal, jadi belum bisa diisolasi",
}


# ---------------------------------------------------------------- what a site is


def look(name):
    """(why it cannot be isolated or "", project folder, PHP version or "", record of its app or None)."""
    if not re.fullmatch(nginx.LABEL, name or "") or not (f := siteroots.conf_of(name)):
        return "missing", None, "", None
    if name in core.PROTECTED:
        return "system", None, "", None
    if previewrec.is_copy(name):
        return "copy", None, "", None
    text = f.read_text(errors="replace")
    if f"proxy_pass http://127.0.0.1:{apache.PORT};" in text:
        return "apache", None, "", None
    root, php = siteroots.read(name, text)
    app = None if root else projects.app_of(name) or worker_behind(name)
    d = siteroots.project_dir(root) if root else Path(app["dir"]) if app else None
    if not d:
        return "foreign", None, "", None
    d = d.resolve()
    why = "static" if root and not php else "disk" if d.parts[:2] == ("/", "Volumes") else ""
    return why, d, php, app


def worker_behind(name):
    """The app of a site that only has a worker: one with the name of the site, or the only one in the folder with that name. start_tasks() finds out whether it
    really is what answers at the port of the site."""
    port, d = projects.port_of_site(name), (core.APPS_DIR / name).resolve()
    rows = [(n, p) for kind, n, p in tasks(d) if kind == "worker"]
    rows = [x for x in rows if x[0] == name] or rows
    return {"dir": str(d), "port": int(port), "worker": rows[0][0]} if port and len(rows) == 1 else None


def settings(d):
    """Every value of its settings, whatever file they are in. Read as text, never by running the project."""
    v = appenv.parse(detect.read(d, ".env"))
    wp = detect.read(d, "wp-config.php")
    return v, (install.wp_get(wp, "DB_HOST") or "") if wp else ""


def local_ports(d):
    """(ports, sockets) on this Mac that the settings of the project point to: its database, its Redis, its Mailpit. Only read when the owner turns the isolation on
    and recorded then: whoever breaks into the site can write in these settings, and would open the Redis of another site by it."""
    v, wp_host = settings(d)
    engines = {previewenv.PORTS[e]: e for e in previewenv.PORTS}
    out, socks = set(), set()
    with contextlib.suppress(previewenv.Refused):
        s = previewenv.find(d)
        if s.engine in previewenv.PORTS and not s.remote:
            out.add(previewenv.PORTS[s.engine])
    for k, x in v.items():
        at = previewenv.location(x) if previewenv.role(k) in ("url", "other") else None
        if at and at[1] in previewenv.LOCAL and (at[2] or 0) in engines:
            out.add(at[2])
        if previewenv.role(k) in ("port", "other") and x.isdigit() and int(x) in engines:
            out.add(int(x))
    if any("redis" in x.lower() for k, x in v.items() if re.search(r"(?:STORE|DRIVER|CONNECTION|URL|URI)$", k)):
        out.add(redis.PORT)
    if v.get("MAIL_HOST") in previewenv.LOCAL[:-1] and v.get("MAIL_PORT") == str(MAIL_PORT):
        out.add(MAIL_PORT)
    if wp_host == "localhost" or v.get("DB_HOST") == "localhost":
        socks.add(MY_SOCKET)
    return sorted(out), sorted(socks)


def tasks(d):
    """[(kind, name, definition)] of the workers and schedules that run in this folder. One that only opens an address runs no code of the project."""
    d = Path(d).resolve()
    out = []
    for kind in ("worker", "job"):
        for n in worker.names(kind):
            p = worker.read_plist(worker.plist_path(kind, n))
            at = Path(str(p.get("WorkingDirectory", "/"))).resolve()
            if (at == d or d in at.parents) and p.get("LabType") != "url":
                out.append((kind, n, p))
    return out


def describe(name, s, d, app, argv=()):
    own = core.ROOT.resolve() / "server/tasks"
    scripts = tuple(p for p in (Path(str(x)).resolve() for x in argv if str(x).startswith("/")) if own in p.parents)
    outputs = tuple(Path(p["StandardOutPath"]).resolve() for _, _, p in tasks(d) if p.get("StandardOutPath"))
    return isolatebox.Site(name, d, tuple(s["ports"]), (app["port"],) if app and app.get("port") else (), outputs, scripts, tuple(s["sockets"]))


def rules_of(name, s, argv=()):
    """(site, rules) for a program of this site as it is now; raises Unproven."""
    why, d, _, app = look(name)
    if why:
        raise Unproven(WHY_NOT[why])
    if str(d) != s.get("dir"):
        raise Unproven("folder situs ini berbeda dari yang diisolasi. Matikan isolasinya, lalu nyalakan lagi")
    site, trial = describe(name, s, d, app, argv), rec.on_trial(s)
    rules = isolatebox.profile(site, s["allow"], trial)
    isolatebox.prove(site, rules, trial)
    return site, rules


# ---------------------------------------------------------------- the programs that launchd starts


def refused(name, e):
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} tidak dijalankan: {e}", flush=True)
    return 75


def label(name):
    return worker.label(KIND, name)


def log(name):
    return rec.state(name) / "log/serve.log"


def php_flags(name):
    """OPcache and uploads want a folder that they can write to; mail() must not find a program that hands over the email outside the box."""
    tmp = rec.state(name).resolve() / "tmp"
    kv = {"opcache.lockfile_path": tmp, "sys_temp_dir": tmp, "upload_tmp_dir": tmp, "session.save_path": tmp, "soap.wsdl_cache_dir": tmp, "sendmail_path": "/usr/bin/false"}
    return [x for k, v in kv.items() for x in ("-d", f"{k}={v}")]


def write_pool(name, v, d):
    """The limits of the shared pool of this PHP version, which the owner may have changed."""
    box = rec.state(name).resolve()
    try:
        shared = (phpenv.conf_dir(v) / "php-fpm.d/dev.conf").read_text()
    except OSError:
        shared = ""
    tuned = re.findall(r"^php_(?:admin_)?(?:value|flag)\[(?!error_log\b)[\w.]+\]\s*=.*$", shared, re.M)
    most = re.search(r"^pm\.max_children\s*=\s*(\d+)", shared, re.M)
    lines = ["[global]", "daemonize = no", f"error_log = {box}/log/fpm.log", "process_control_timeout = 10s", f"[{name}]", f"listen = {isolatebox.sock(name, v)}", "listen.mode = 0600"]
    lines += ["pm = ondemand", f"pm.max_children = {most[1] if most else 8}", "pm.process_idle_timeout = 30s", f"chdir = {d}", "security.limit_extensions = .php", *tuned]
    lines += [f"php_admin_value[error_log] = {box}/log/php.log", "php_admin_flag[log_errors] = on"]
    lines += [f"env[{k}] = {x}" for k, x in isolatebox.environment(name, {"PATH": ":".join(worker.BASE_PATH[1:])}).items()]
    f = box / "fpm.conf"
    f.write_text("\n".join(lines) + "\n")
    f.chmod(0o600)


def trim(f):
    with contextlib.suppress(OSError):
        if f.stat().st_size > KEEP_LOG:
            f.write_text(tail_file(f, 500, KEEP_LOG // 2) + "\n")


def serve(name):
    """Become the PHP of this site, in its box. Returns an exit code only when it did not: launchd tries again later, except after 0."""
    try:
        s = rec.of(name)
        if s is None:
            return 0
        isolatebox.folders(name)
        for x in ("serve.log", *isolatebox.PHP_LOGS):
            trim(log(name).with_name(x))
        why, d, v, _ = look(name)
        if why or not v:
            raise Unproven(WHY_NOT.get(why, "situs ini tidak memakai PHP"))
        write_pool(name, v, d)
        _, rules = rules_of(name, s)
        at = isolatebox.sock(name, v)
        fd = boxkit.listener(at).detach()
    except (Unproven, rec.Damaged, OSError, ValueError) as e:
        return refused(name, e)
    keep = {k: x for k, x in os.environ.items() if k in ("LANG", "LC_NUMERIC", "TZ", "USER", "LOGNAME")}
    env = {**isolatebox.environment(name, keep), "PATH": ":".join(worker.BASE_PATH[1:]), "FPM_SOCKETS": f"{at}={fd}"}  # how PHP-FPM hands its sockets to itself when it reloads
    os.chdir(d)
    sys.stdout.flush()
    fpm = str(phpenv.php_home(v) / "sbin/php-fpm")
    os.execve(SANDBOX, isolatebox.boxed(rules, [fpm, "-F", "-y", rec.state(name).resolve() / "fpm.conf", *php_flags(name)]), env)


SHIMS = core.HOME / ".local/share/mise/shims"


def without_mise(argv, d, env):
    """(command, PATH) without the programs of mise in front: those read settings in the home folder, which is closed. The runtimes themselves stay readable."""

    def ask(*args):  # in a box as well: mise.toml in the folder of the site can name programs that mise runs to answer
        cmd, inside = guarded(d, [MISE, *args], core.ENV)
        return sh(cmd, env=inside, cwd=str(d)).stdout

    found = ask("bin-paths").split("\n") if Path(MISE).exists() else []
    path = [x for x in env.get("PATH", "").split(":") if x and Path(x) != SHIMS]
    if Path(argv[0]).parent == SHIMS:
        name = Path(argv[0]).name
        real = ask("which", name).strip()
        if not real:
            raise Unproven(f"{name} belum terpasang; pasang di halaman Runtime")
        argv = [name if name in ("npm", "pnpm") else str(Path(real).resolve()), *argv[1:]]
        path.insert(0, str(Path(real).resolve().parent))
    argv, more = unwrapped(argv, d)
    return argv, ":".join(dict.fromkeys([*more, *path, *(str(Path(x).resolve()) for x in found if x)]))


def execute(name, argv):
    """Become this command of a worker, a schedule or the app of the site, in the box of the site."""
    try:
        at = os.getcwd()
        os.chdir("/")  # nothing that runs before the box may take its settings from the folder of the site
        s = rec.of(name)
        if s is None:  # its definition says that it belongs in a box, and the record does not: somebody has to look at that
            raise Unproven("isolasi situs ini tidak tercatat menyala. Nyalakan atau matikan isolasinya lagi")
        isolatebox.folders(name)
        env = {k: x for k, x in os.environ.items() if k not in appenv.NOT_OURS and k not in ("SSH_AUTH_SOCK", "MACPANEL_HOME")}
        if len(argv) > 4 and str(argv[2]).endswith("/" + launchd.LOADER):
            env = {**appenv.parse(detect.read(Path(argv[3]).parent, Path(argv[3]).name), env), **env}
            argv = argv[4:]
        _, rules = rules_of(name, s, argv)
        argv, path = without_mise(list(argv), Path(s["dir"]), env)
    except (Unproven, rec.Damaged, OSError, ValueError) as e:
        return refused(name, e)
    sys.stdout.flush()
    os.chdir(at)
    os.execve(SANDBOX, isolatebox.boxed(rules, argv), {**isolatebox.environment(name, env), "PATH": path})


# ---------------------------------------------------------------- start and stop


def agent(name):
    env = {"PATH": core.ENV["PATH"], "HOME": str(core.HOME), "MACPANEL_HOME": str(core.ROOT)}
    return dict(
        Label=label(name),
        ProgramArguments=[core.LABBIN, "isolate", "_serve", name],
        EnvironmentVariables=env,
        StandardOutPath=str(log(name)),
        StandardErrorPath=str(log(name)),
        RunAtLoad=True,
        KeepAlive={"SuccessfulExit": False},
        ThrottleInterval=5,
        ExitTimeOut=15,
        ProcessType="Interactive",  # visitors wait for it
    )


def stop_php(name):
    target = f"gui/{UID}/{label(name)}"
    worker.lc("bootout", target)
    if not launchd.wait_gone(worker.lc, target, tries=100):
        raise Unproven("macOS tidak mau menghentikan PHP situs ini")
    worker.plist_path(KIND, name).unlink(missing_ok=True)
    for f in (isolatebox.RUN / name).glob("*.sock"):
        f.unlink()


def end(name):
    """Kill what is left in the box, such as a program that left its parent. Raises Unproven when something is still there."""
    for _ in range(20):
        left = isolatebox.members(name)
        if not left:
            return
        for p in left:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(p, signal.SIGKILL)
        time.sleep(0.1)
    raise Unproven("program situs ini tidak mau berhenti")


FAILURE = re.compile(r"(?:Uncaught )?(?:\w*(?:Error|Exception)\b|panic:|fatal error:)")


def reason(f):
    """Why a program ended, in its own words. Node writes its version below them."""
    lines = [x.strip() for x in tail_file(f, 20).splitlines() if x.strip()] if f.exists() else []
    own = [x.split("tidak dijalankan: ", 1)[1] for x in lines if "tidak dijalankan: " in x]
    return (own or [x for x in lines if FAILURE.match(x)] or lines or [""])[-1][-300:]


def wait(answers, f, secs, what):
    until = time.monotonic() + secs
    while not answers():
        if time.monotonic() > until or (f.exists() and "tidak dijalankan:" in tail_file(f, 5)):
            raise Unproven(reason(f) or f"{what} tidak menjawab")
        time.sleep(0.2)


def start_php(name, v):
    """(Re)start the PHP of this site and wait until it answers, from inside its box."""
    stop_php(name)
    isolatebox.folders(name)
    boxkit.own_file(log(name), empty=True)
    f = worker.plist_path(KIND, name)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.tmp")
    tmp.write_bytes(plistlib.dumps(agent(name)))
    tmp.chmod(0o644)
    tmp.replace(f)
    r = launchd.bootstrap(worker.lc, f"gui/{UID}", f)
    if r.returncode:
        raise Unproven("launchctl: " + ((r.stderr or r.stdout).strip()[:200] or "tanpa pesan"))
    wait(lambda: boxkit.php_answers(isolatebox.sock(name, v)), log(name), PHP_SECS, "PHP situs ini")
    if not isolatebox.members(name):
        raise Unproven("PHP situs ini tidak terbukti terisolasi, jadi dihentikan")


def port_answers(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def app_log(name, app):
    return worker.LOGS / f"{app.get('worker', name)}.log"


def listeners(port):
    return {int(x) for x in sh(["/usr/sbin/lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-t"]).stdout.split()}


def start_tasks(name, d, app, boxed=True):
    """Load the app, the workers and the schedules of the site again, the way the record says now, and wait for its app."""
    for kind, n, p in tasks(d):
        f = Path(p.get("StandardOutPath", "/dev/null"))
        if app and n == app.get("worker", name) and kind == "worker" and f.is_file():
            target = f"gui/{UID}/{worker.label(kind, n)}"
            worker.lc("bootout", target)  # first: it can still be saying that it was refused
            launchd.wait_gone(worker.lc, target, tries=100)
            f.write_text("")  # what an earlier run said is not why this one fails
        why = worker.load_again(kind, n)
        if why:
            raise Unproven(f"{n} tidak bisa dimulai ulang: {why}")
    if not app or not app.get("port"):
        return
    wait(lambda: port_answers(app["port"]), app_log(name, app), APP_SECS, "aplikasi situs ini")
    if boxed and not listeners(app["port"]) & {*isolatebox.members(name)}:
        raise Unproven("aplikasi situs ini tidak terbukti terisolasi, jadi dihentikan")


# ---------------------------------------------------------------- the address


def load_config():
    from labcli import public  # here, not at the top: public starts the isolation of a site

    public.sync()
    t = nginx.nginx_test()
    why = (t.stdout + t.stderr).strip()[-300:] if t.returncode else nginx.reload_and_wait()
    if why:
        raise Unproven("nginx: " + why)


def close_doors(s):
    """What a server on this Mac gives to everybody who can reach its port. s: the record of a site."""
    if str(pgdoor.PORT) not in [*map(str, s["ports"]), *rec.allowed(s, "port")]:
        return
    try:
        if pgdoor.close():
            print("PostgreSQL sekarang meminta kata sandi untuk replikasi dari Mac ini; pengaturan lamanya disimpan di samping pg_hba.conf")
        if pgdoor.lets_anybody_in():
            print("PERINGATAN: PostgreSQL di Mac ini menerima sambungan tanpa kata sandi, jadi situs ini bisa membuka semua database di dalamnya")
    except pgdoor.Failed as e:
        raise Unproven(str(e)) from e


# ---------------------------------------------------------------- on and off


def on(name, trial=False, if_possible=False):
    """Move a site into its box. When anything of it does not work there, everything is put back and SystemExit ends the command. if_possible: a site that needs no box or
    cannot have one is no failure (`macpanel public on`)."""
    why, d, v, app = look(name)
    if why and if_possible and why not in ("missing", "system"):
        if why not in ("static", "copy"):
            print(f"PERINGATAN: {name} dibuka tanpa isolasi: {WHY_NOT[why]}")
        return
    if why:
        die(WHY_NOT[why])
    was = rec.read()["sites"].get(name)
    if was and was["on"] and was.get("done") and rec.on_trial(was) == trial and state(name, was)["state"] != "failed":
        print(f"OK: {name} sudah terisolasi")
        return
    moved = False

    def back():
        try:
            undone(name, d, app, was, moved)
            text = "isolasi dibatalkan; situsnya berjalan seperti semula"
        except (Unproven, OSError) as e:
            text = f"PERINGATAN: isolasi dibatalkan, tetapi {name} belum berjalan seperti semula: {e}"
        with contextlib.suppress(OSError):  # the output may already be gone (the panel is down)
            print(text, flush=True)

    with undo.on_failure(back):
        try:
            print("== siapkan isolasi ==", flush=True)
            until = int(time.time()) + rec.TRIAL_DAYS * 86400 if trial else 0
            again = was and was["on"]
            ports, socks = (was["ports"], was["sockets"]) if again and was.get("done") else local_ports(d)
            if ports:
                print(f"situs ini tetap bisa memakai port {', '.join(map(str, ports))} di Mac ini, sesuai pengaturannya")
            now = rec.update(name, on=True, since=was["since"] if again else int(time.time()), trial_until=until, dir=str(d), php=v, rules=isolatebox.RULES, ports=ports, sockets=socks, done=False)
            isolatebox.folders(name)
            if not again:
                isolatelog.write(name, {"at": int(time.time()), "rows": []})  # an earlier time in the box is another story
            rules_of(name, now)
            close_doors(now)
            if v:
                print("== jalankan PHP khusus situs ini ==", flush=True)
                start_php(name, v)
            f, moved = siteroots.conf_of(name), True  # from here on there is something to put back
            if isolaterun.point(f, name, own=True):
                load_config()
            for x in nginxlinks.content(f.read_text(), d)[1][:5]:
                print(f"PERINGATAN: tautan {x} di folder yang dilayani tidak disajikan selama situs ini terisolasi")
            if tasks(d):
                print("== mulai ulang aplikasi, worker, dan jadwalnya ==", flush=True)
                start_tasks(name, d, app)
            rec.update(name, done=True)  # a command that was killed before this can be given again
        except (Unproven, rec.Damaged, OSError) as e:
            tell_refused(name)
            die(f"{name} belum bisa diisolasi: {e}")
    print(f"OK: {name} terisolasi" + (f", masa percobaan {rec.TRIAL_DAYS} hari" if trial else ""))


def tell_refused(name, most=5):
    """Why a program does not work in its box is seldom in its own words: it only finds that a file is not there."""
    with contextlib.suppress(rec.Damaged, OSError):
        isolatelog.collect()
        got = isolatelog.rows(name)
        for r in got[:most]:
            print(f"ditolak: {r['program']} {isolatelog.words(r['op'])} {r['what']}")


def undone(name, d, app, was, moved):
    if was and was["on"] and was.get("done"):
        rec.update(name, **was)
        restart(name)
        return
    rec.update(name, **{**(was or {}), "on": False})
    if moved and isolaterun.point(siteroots.conf_of(name), name, own=False):
        load_config()
    with contextlib.suppress(Unproven):
        stop_php(name)
    start_tasks(name, d, app, boxed=False)
    end(name)
    nginxlinks.file(name).unlink(missing_ok=True)
    rec.forget(name) if was is None else rec.update(name, done=True)


def off(name):
    """Take a site out of its box. What the owner allowed is kept for the next time."""
    s = rec.read()["sites"].get(name)
    if not s or not s["on"] and s.get("done", True):
        print(f"OK: {name} tidak terisolasi")
        return
    _, d, _, app = look(name)
    d = d or Path(s["dir"])
    rec.update(name, on=False, trial_until=0, done=False)
    try:
        f = siteroots.conf_of(name)
        if f and isolaterun.point(f, name, own=False):
            load_config()
        stop_php(name)
        start_tasks(name, d, app, boxed=False)
        end(name)
    except (Unproven, OSError) as e:
        die(f"isolasi {name} dimatikan, tetapi belum semuanya kembali: {e}")
    rec.update(name, done=True)
    nginxlinks.file(name).unlink(missing_ok=True)
    print(f"OK: {name} tidak lagi terisolasi")


def forget(name):
    """The site has been removed, and its folder may still be there. Its workers and schedules are paused: outside the box they would do what somebody may have left in
    that folder."""
    s = rec.read()["sites"].get(name)
    if s is None:
        return
    if s["on"]:
        for kind, n, _ in tasks(s["dir"]):
            worker.disable(kind, n)
        try:
            stop_php(name)
            end(name)
        except (Unproven, OSError) as e:
            die(str(e))
    for d in (rec.state(name), isolatebox.RUN / name):
        shutil.rmtree(d, ignore_errors=True)
    nginxlinks.file(name).unlink(missing_ok=True)
    rec.forget(name)


def restart(name):
    """Start everything of an isolated site again, so that the rules as they are now apply."""
    why, d, v, app = look(name)
    if why:
        raise Unproven(WHY_NOT[why])
    close_doors(rec.of(name))
    if v:
        start_php(name, v)
    if isolaterun.point(siteroots.conf_of(name), name, own=True):
        load_config()
    start_tasks(name, d, app)
    rec.update(name, rules=isolatebox.RULES, php=v)


def restart_php(a):
    """For a deploy (isolaterun.py)."""
    _, _, v, _ = look(a.name)
    if not v or rec.of(a.name) is None:
        die("situs ini tidak punya PHP yang terisolasi")
    try:
        start_php(a.name, v)
        if isolaterun.point(siteroots.conf_of(a.name), a.name, own=True):  # `artisan storage:link` is a step of a deploy
            load_config()
    except (Unproven, OSError) as e:
        die(f"PHP situs ini tidak menjawab: {e}")
    rec.update(a.name, php=v)
    print("PHP situs ini dimulai ulang dan tetap terisolasi")


def renew(_=None):
    """After an update of MacPanel, and now and then: start the sites again that run under older rules, or whose trial is over."""
    failed = 0
    for name in rec.names():
        s = rec.of(name)
        over = s["trial_until"] and not rec.on_trial(s)
        gone = s.get("php") and not worker.plist_path(KIND, name).exists()  # restored from a backup, which leaves this agent out
        if s.get("rules") == isolatebox.RULES and not over and not gone:
            continue
        if over:
            rec.update(name, trial_until=0)
        try:
            with deploy.only_one(name):
                restart(name)
            print(f"OK: {name} dimulai ulang dengan aturan isolasi yang baru" + (", masa percobaannya selesai" if over else ""))
        except (Unproven, OSError) as e:
            failed = 1
            print(f"PERINGATAN: {name} belum berjalan lagi dalam isolasinya: {e}")
    return failed


# ---------------------------------------------------------------- what the owner allows


def place(kind, what):
    """What is recorded for something that the owner allows; ends the command when nobody can allow it."""
    if kind == "port":
        if not re.fullmatch(r"[1-9]\d{0,4}", what) or int(what) > 65535:
            die("port harus angka 1 sampai 65535")
        if int(what) in isolatebox.PANEL_PORTS:
            die("port itu milik MacPanel atau SSH, jadi tidak pernah bisa diizinkan")
        return what
    p = Path(what).expanduser()
    if not p.is_absolute() or not p.is_dir() or not str(p).isprintable():
        die("isi path lengkap sebuah folder yang ada")
    p = p.resolve()
    if any(p == x or x in p.parents for x in (Path(y).resolve() for y in isolatebox.never())):
        die("folder itu berisi kunci, rahasia panel, atau backup, jadi tidak pernah bisa diizinkan")
    if isolatelog.too_wide(p):
        die("folder itu terlalu luas: isolasinya tidak lagi melindungi apa pun. Pilih folder di dalamnya")
    return str(p)


def allow(a, wanted):
    s = rec.read()["sites"].get(a.name)
    if not s or not s["on"]:
        die(f"{a.name} tidak terisolasi")
    what = place(a.kind, a.what) if wanted else a.what
    left = [x for x in s["allow"] if (x["kind"], x["what"]) != (a.kind, what)]
    if len(left) == len(s["allow"]) and not wanted:
        die("itu tidak ada di daftar yang diizinkan")
    if len(left) != len(s["allow"]) and wanted:
        print("OK: itu sudah diizinkan")
        return
    if wanted and len(left) >= rec.MAX_ALLOWED:
        die(f"paling banyak {rec.MAX_ALLOWED} izin per situs")
    now = [*left, *([{"kind": a.kind, "what": what, "at": int(time.time())}] if wanted else [])]
    rec.update(a.name, allow=now)
    try:
        restart(a.name)
    except (Unproven, OSError) as e:
        rec.update(a.name, allow=s["allow"])
        try:
            restart(a.name)
        except (Unproven, OSError) as x:
            die(f"izinnya tidak diubah, tetapi {a.name} belum berjalan lagi: {x}")
        die(f"tidak diubah: {e}")
    print(f"OK: {'diizinkan' if wanted else 'izin dicabut'}, dan {a.name} dimulai ulang")


# ---------------------------------------------------------------- what the panel shows


def state(name, s):
    """off, on, trial, failed, busy while a command starts it again, or none with the reason why this site has no box."""
    why, d, v, app = look(name)
    if why:
        return {"state": "none", "why": why}
    out = {"state": "off", "why": "", "since": 0, "trial_until": 0, "allow": []}
    if s and not s.get("done", True):
        if deploy.held(name):
            return out | {"state": "busy"}
        bad = "isolasi situs ini belum selesai dinyalakan. Ulangi" if s["on"] else "isolasi situs ini belum selesai dimatikan. Ulangi"
        return out | {"state": "failed", "error": bad}
    if not s or not s["on"]:
        return out
    out |= {"state": "trial" if rec.on_trial(s) else "on", "since": s["since"], "trial_until": s["trial_until"], "allow": s["allow"]}
    bad = ""
    if v and not boxkit.php_answers(isolatebox.sock(name, v)):
        bad = reason(log(name)) or "PHP situs ini tidak menjawab"
    elif app and app.get("port") and not port_answers(app["port"]):
        bad = reason(app_log(name, app)) or "aplikasi situs ini tidak menjawab"
    else:
        with contextlib.suppress(Unproven):
            here = {*isolatebox.members(name)}
            if app and app.get("port") and not listeners(app["port"]) & here:
                bad = "aplikasi situs ini berjalan di luar isolasinya"
    return out | ({"state": "busy"} if bad and deploy.held(name) else {"state": "failed", "error": bad} if bad else {})


def status(a):
    try:
        sites = rec.load()["sites"]
    except rec.Damaged:
        if a.json:
            print(json.dumps({"damaged": True, "sites": {}}))
            return 0
        die(rec.DAMAGED)
    wanted = [a.name] if a.name else siteroots.names()
    out = {n: state(n, sites.get(n)) for n in wanted}
    if a.json:
        print(json.dumps({"damaged": False, "sites": out}))
        return 0
    for n, x in out.items():
        print(f"{n:32} {x['state']:7} {x.get('error') or WHY_NOT.get(x['why'], '')}".rstrip())
    return 0


def denied(a):
    s = rec.read()["sites"].get(a.name)
    if not s or not s["on"]:
        die(f"{a.name} tidak terisolasi")
    readable = isolatelog.collect()
    got = isolatelog.rows(a.name, s["allow"])
    if a.json:
        print(json.dumps({"readable": readable, "rows": got}))
        return
    if not readable:
        print("PERINGATAN: log macOS tidak terbaca, jadi yang terbaru belum masuk. Hanya akun administrator yang bisa membacanya", file=sys.stderr)
    for r in got:
        print(f"{r['times']:>6}x  {r['program']:16} {r['op']:20} {r['what']}{'  (tidak bisa diizinkan)' if r['never'] else ''}")
    if not got:
        print("tidak ada yang ditolak")


def alone(name):
    """One command per site at a time, and none during a deploy: both start everything of the site again."""
    if not re.fullmatch(nginx.LABEL, name or ""):
        die(WHY_NOT["missing"])
    return deploy.only_one(name)


def on_cmd(a):
    with alone(a.name):
        return on(a.name, a.trial, a.if_possible)


def off_cmd(a):
    with alone(a.name):
        return off(a.name)


def allow_cmd(a):
    with alone(a.name):
        return allow(a, a.act == "allow")


def serve_cmd(a):
    return serve(a.name)


def exec_cmd(a):
    return execute(a.name, a.argv[1:] if a.argv[:1] == ["--"] else a.argv)


def forget_cmd(a):
    return forget(a.name)


def collect_cmd(_):
    return 0 if isolatelog.collect() else 1


def isolate(a):
    return {
        "status": status,
        "on": on_cmd,
        "off": off_cmd,
        "allow": allow_cmd,
        "revoke": allow_cmd,
        "denied": denied,
        "_serve": serve_cmd,
        "_php": restart_php,
        "_exec": exec_cmd,
        "_renew": renew,
        "_forget": forget_cmd,
        "_collect": collect_cmd,
    }[a.act](a)
