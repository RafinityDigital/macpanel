"""macpanel laravel detect: detection of Laravel projects and suggestions for the scheduler cron / queue worker, hermetic (temporary folder)."""

import json
import plistlib

import pytest
from labcli import laravel as L


@pytest.fixture
def env(tmp_path, monkeypatch):
    www = tmp_path / "wwwroot"
    sites = tmp_path / "sites"
    agents = tmp_path / "agents"
    for d in (www, sites, agents):
        d.mkdir()
    monkeypatch.setattr(L, "WWW", www)
    monkeypatch.setattr(L, "SITES", sites)
    monkeypatch.setattr(L, "AGENTS", agents)
    return www, sites, agents


def make(env, site, *, php="8.3", kernel="", env_text="", files=None, composer=None, sub="", conf_root=None):
    www, sites, _ = env
    proj = www / site / sub if sub else www / site
    (proj / "public").mkdir(parents=True)
    (proj / "app/Console").mkdir(parents=True)
    (proj / "artisan").write_text("<?php\n")
    if kernel:
        (proj / "app/Console/Kernel.php").write_text(kernel)
    if env_text:
        (proj / ".env").write_text(env_text)
    for rel, text in (files or {}).items():
        f = proj / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    (proj / "composer.json").write_text(json.dumps(composer or {"require": {"laravel/framework": "^11.0"}}))
    root = conf_root or str(proj / "public")
    (sites / f"{site}.conf").write_text(f"server {{\n  root {root};\n  fastcgi_pass unix:/opt/homebrew/var/run/php-fpm-dev-{php}.sock;\n}}\n")
    return proj


def task(env, kind, name, workdir, args):
    (env[2] / f"com.lab.{kind}.{name}.plist").write_bytes(plistlib.dumps({"WorkingDirectory": str(workdir), "ProgramArguments": args}))


KERNEL = """<?php
class Kernel {
    protected function schedule($schedule) {
        $schedule->command('backup:clean')->daily();
        // $schedule->command('mati')->daily();
        $schedule->command('untung:backup')->daily();
        Schedule::command('x')->hourly();
    }
}
"""


def one(env):
    r = L.projects()
    assert len(r) == 1
    return r[0]


def test_schedule_counted_ignoring_comments_and_recommended(env):
    make(env, "untung", kernel=KERNEL, env_text="QUEUE_CONNECTION=sync\nAPP_KEY=base64:JANGANBOCOR\n")
    p = one(env)
    assert p["schedule"]["count"] == 3
    assert p["schedule"]["state"] == "recommended"
    assert p["schedule"]["name"] == "untung-scheduler" and p["schedule"]["cmd"] == "php artisan schedule:run"
    assert p["php"] == "8.3" and p["laravel"] == "^11.0"


def test_schedule_defined_in_routes_console_laravel_11_style(env):
    make(env, "l11", files={"routes/console.php": "<?php\nSchedule::command('inspire')->hourly();\nSchedule::job(new X)->daily();\n"})
    p = one(env)
    assert p["schedule"]["count"] == 2 and p["schedule"]["state"] == "recommended"


def test_project_without_schedule_is_unused(env):
    make(env, "polos", kernel="<?php class Kernel { protected function schedule($s) {} }")
    p = one(env)
    assert p["schedule"]["count"] == 0 and p["schedule"]["state"] == "unused"


def test_sync_queue_needs_no_worker_even_if_dispatch_used(env):
    make(env, "a", env_text="QUEUE_CONNECTION=sync", files={"app/Jobs/X.php": "<?php class X implements ShouldQueue {}"})
    q = one(env)["queue"]
    assert q["connection"] == "sync" and q["users"] == 1 and q["state"] == "sync"


def test_database_queue_without_dispatch_is_unused(env):
    make(env, "a", env_text="QUEUE_CONNECTION=database", files={"app/Models/M.php": "<?php class M {}"})
    q = one(env)["queue"]
    assert q["state"] == "unused" and q["users"] == 0 and q["connection"] == "database"


def test_database_queue_with_dispatch_is_recommended(env):
    make(env, "a", env_text='QUEUE_CONNECTION="redis"', files={"app/Http/C.php": "<?php Job::dispatch($x);", "Modules/A/J.php": "<?php dispatch(new Foo());"})
    q = one(env)["queue"]
    assert q["state"] == "recommended" and q["users"] == 2 and q["connection"] == "redis" and q["cmd"].startswith("php artisan queue:work")


def test_missing_env_with_dispatch_asks_to_check(env):
    make(env, "a", files={"app/J.php": "<?php class J implements ShouldQueue {}"})
    assert one(env)["queue"]["state"] == "check"


def test_horizon_uses_horizon_command(env):
    make(env, "a", env_text="QUEUE_CONNECTION=redis", files={"app/J.php": "<?php J::dispatch();"}, composer={"require": {"laravel/horizon": "^5", "laravel/framework": "^11.0"}})
    q = one(env)["queue"]
    assert q["horizon"] is True and q["cmd"] == "php artisan horizon"


def test_existing_tasks_are_recognised_by_folder_and_command(env):
    proj = make(env, "a", kernel=KERNEL, env_text="QUEUE_CONNECTION=redis", files={"app/J.php": "<?php J::dispatch();"})
    other = env[0] / "lain"
    other.mkdir()
    task(env, "job", "sch", proj, ["/opt/php", "artisan", "schedule:run"])
    task(env, "worker", "q1", proj, ["/opt/php", "artisan", "queue:work"])
    task(env, "worker", "q2", proj, ["/opt/php", "artisan", "queue:work"])
    task(env, "job", "salah-folder", other, ["/opt/php", "artisan", "schedule:run"])
    task(env, "worker", "q-lain", other, ["/opt/php", "artisan", "queue:work"])
    p = one(env)
    assert p["schedule"]["state"] == "present" and p["schedule"]["task"] == "sch"
    assert p["queue"]["state"] == "present" and p["queue"]["workers"] == ["q1", "q2"]


def test_task_in_other_folder_is_not_counted(env):
    proj = make(env, "a", kernel=KERNEL)
    other = env[0] / "lain"
    other.mkdir()
    task(env, "job", "sch", other, ["/opt/php", "artisan", "schedule:run"])
    assert one(env)["schedule"]["state"] == "recommended"
    assert proj.exists()


def test_project_in_subfolder_and_non_laravel_ignored(env):
    make(env, "shop", sub="app")
    www, sites, _ = env
    (www / "statis" / "public").mkdir(parents=True)  # without artisan
    (sites / "statis.conf").write_text(f"server {{\n  root {www / 'statis' / 'public'};\n}}\n")
    (sites / "proxy.conf").write_text("server {\n  proxy_pass http://127.0.0.1:8787;\n}\n")
    # has artisan, but the root is not a public folder: not a Laravel site served through public/
    (www / "akar" / "web").mkdir(parents=True)
    (www / "akar" / "artisan").write_text("x")
    (sites / "akar.conf").write_text(f"server {{\n  root {www / 'akar' / 'web'};\n}}\n")
    r = L.projects()
    assert [p["site"] for p in r] == ["shop"]


def test_root_outside_wwwroot_or_symlink_escape_ignored(env, tmp_path):
    www, sites, _ = env
    out = tmp_path / "luar"
    (out / "public").mkdir(parents=True)
    (out / "artisan").write_text("x")
    (sites / "luar.conf").write_text(f"server {{\n  root {out / 'public'};\n}}\n")
    link = www / "tautan"
    link.symlink_to(out)
    (sites / "tautan.conf").write_text(f"server {{\n  root {link / 'public'};\n}}\n")
    assert L.projects() == []


def test_only_queue_connection_is_read_from_env(env, capsys):
    make(env, "a", env_text="DB_PASSWORD=RAHASIA-SANGAT\nQUEUE_CONNECTION=database\nAPP_KEY=base64:KUNCI\n")
    L.run(type("A", (), {"act": "detect"}))
    out = capsys.readouterr().out
    assert "RAHASIA" not in out and "KUNCI" not in out
    assert json.loads(out)["projects"][0]["queue"]["connection"] == "database"


def test_hostile_values_are_not_echoed(env):
    make(env, "a", env_text="QUEUE_CONNECTION=sync; rm -rf /\n", composer={"require": {"laravel/framework": 'jahat"; $(x)'}})
    p = one(env)
    assert p["queue"]["connection"] == ""
    assert p["laravel"] == ""


def test_long_site_name_gets_valid_task_names(env):
    make(env, "proyek-dengan-nama-yang-sangat-panjang-sekali")
    p = one(env)
    assert len(p["schedule"]["name"]) <= 39 and len(p["queue"]["name"]) <= 39
    assert L.TASK_NAME_RE.match(p["schedule"]["name"]) and L.TASK_NAME_RE.match(p["queue"]["name"])


def test_site_name_that_cannot_be_a_task_name_gets_empty_names(env):
    make(env, "1-angka-dulu")
    p = one(env)
    assert p["schedule"]["name"] == "" and p["queue"]["name"] == ""


def test_scan_skips_vendor_and_does_not_follow_symlinks(env, tmp_path):
    proj = make(env, "a", env_text="QUEUE_CONNECTION=redis", files={"app/vendor/x.php": "<?php J::dispatch();"})
    out = tmp_path / "luar"
    out.mkdir()
    (out / "J.php").write_text("<?php J::dispatch();")
    (proj / "app" / "tautan").symlink_to(out)
    assert one(env)["queue"]["users"] == 0
