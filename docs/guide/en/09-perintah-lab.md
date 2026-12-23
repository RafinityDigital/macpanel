# lab commands

`lab` is the Terminal command the panel uses behind the scenes. You can also use it directly. All commands reject invalid arguments and are idempotent.

## Uninstall

`lab uninstall` removes MacPanel and, if requested, its bundled apps. Without `--apply` it only prints a plan and changes nothing, so always review the plan first.

```
lab uninstall --level 1                      # plan: panel only
lab uninstall --level 2                      # plan: + apps stopped (packages and data stay)
lab uninstall --level 3 --backup-dir ~/Backups-macpanel   # plan: everything
lab uninstall --level 1 --apply              # execute
```

- The plan prints exactly what is removed, followed by a list of what stays after that level. Uninstalling is refused while a firewall change is waiting to be kept. Add `--lang en` to print the plan, questions, and errors in English; the panel adds it for you when it is set to English.
- If all-apps mode (TUN) is installed, you run the first step of levels 1 to 3 yourself: `sudo /bin/bash /Library/MacPanelTun/remove.sh`. While `/Library/MacPanelTun` exists nothing is removed, so the Mac can't lose its internet connection.
- **Level 1**: the panel LaunchAgent, the `panel.lab` site in nginx, npm proxy, daily backup, every proxy connection (WARP, mihomo, `com.macminiops.proxy.*`), encrypted DNS, the root firewall helper, the panel encryption key in Keychain, and the panel cache and logs. macOS proxy and DNS settings are restored first; if they still point to MacPanel, the process stops before the connections are removed. **Port blocks, including RustDesk, stay in effect.** Databases, apps, workers, cron jobs, and logrotate keep running. **Your other sites are still served, also after nginx or the Mac restarts**: the nginx configuration, certificates, and `.lab` DNS are not removed. If nginx rejects its configuration once the panel site is gone, that site is put back and the uninstall stops before the panel agents are removed. A copy of the panel site is kept at `~/MacPanel/server/nginx/panel.conf.bak-<time>`. To install the panel again, run `./install.sh` from `~/MacPanel/server/panel`; the nginx configuration and the list of devices allowed to open the panel are used again. Accounts with 2FA need `panel user 2fa off <name>` and then `panel user 2fa on <name>`, because level 1 also deletes their encryption key.
- **Level 2**: adds stopping and removing from login nginx, PHP-FPM, databases, Redis, Mailpit, Netdata, dnsmasq, Colima, 9router, Kuma, and logrotate. The `nginx.conf` link to `~/MacPanel` is removed and the Homebrew default restored. Workers and cron jobs are stopped after their definitions are copied to `~/MacPanel/server/saved-agents`. Port blocks are removed, so the RustDesk ports and other blocked ports are open to the home network again. Packages and data remain.
- **Level 3**: adds a final backup to a folder **outside** `~/MacPanel`, verified (hash and archive readability) before anything is deleted; then the bundled Homebrew packages, database data, the mkcert CA, `~/.config/macminiops`, and `~/MacPanel` are deleted. You must retype the machine name (or `--confirm-host NAME`); `--yes` does not skip this confirmation. It is aborted if free space is insufficient or the backup fails verification.
- Docker tools (`colima`, `docker`, `docker-compose`, `lima`) are **not** removed at level 3 unless you add `--with-docker-tools` or answer yes when asked; you may be using them outside the panel.
- Levels 1 to 3 never touch Tailscale (see level 4 and `lab tailscale` below), the RustDesk app, Hermes, Homebrew itself, and toolchains (mise, go, node, composer).
- Run as a regular user; `sudo` is called per step and asks for your password. The panel only displays the command (bottom of Settings) and does not run it.
- The final backup folder contains `config.tar.gz`, which holds credentials; store it carefully (permissions 0600).

## Closing a port to the home network

`lab firewall` uses the built-in macOS firewall (pf) to reject incoming connections to a single port from other devices on the LAN. The service keeps running; only the inbound path is closed.

```
lab firewall block 8080 --dry-run   # see the steps, without changing anything
lab firewall block 8080             # close (loopback and tailnet still allowed)
lab firewall block 8080 --allow none  # close, only loopback allowed
lab firewall status                 # list blocked ports and which are active in the kernel
lab firewall verify                 # proof that the rule is really active in the kernel
lab firewall unblock 8080           # reopen
lab firewall install                # install the helper ONCE (sudo); afterwards no sudo
lab firewall block 3000 --allow none --revert-after 60   # automatically revert in 60 seconds unless confirmed
lab firewall confirm                # keep a change that is waiting for automatic revert
```

- **One-time installation**: `lab firewall install` asks for the `sudo` password once in your terminal, then installs a small root-owned helper. From the panel, enter the Mac login password in the firewall card: the panel passes it via stdin to the same command (only that command), without storing or logging it; wrong attempts are limited to 5 per 10 minutes. `lab firewall uninstall` (or the Remove button) removes the helper and all rules without `sudo`. After that, `block`, `unblock`, and the panel buttons no longer need `sudo`. Without the helper, commands still work with `sudo` per step as before.
- **Helper limits**: it only changes the port list (block from LAN or block entirely), accepts no other commands, and only answers the user who installed it. The panel itself holds no root privileges.
- **Safeguards**: port 22 (SSH) cannot be blocked. Important ports (53, 80, 443, 9100, 9101, 41641) may only be blocked from the LAN, not entirely. A full block through the panel is automatically reverted after 60 seconds unless confirmed, so you do not lock yourself out.
- Rules are reloaded automatically at boot by a LaunchDaemon. At boot, the port is closed first and then **waits for Tailscale with no time limit**; as soon as Tailscale is ready, the tailnet allowance is applied automatically. Changes to the port list are also reloaded without a restart.
- The existing pf configuration is backed up (`.bak.<time>`) and the rule syntax is tested before replacing it.
- Port 22 (SSH) is rejected because blocking it could lock you out of your own machine.
- Testing from this machine through the LAN IP does not prove the port is closed (local connections go through loopback). Test from another device on the same network.

## Websites
```
lab site add <nama> <folder> [--php 8.4] [--wordpress] [--apache]
lab site list | remove <nama>
lab site enable|disable <nama>               # activate / pause
lab site cert <nama>                         # renew certificate
lab siteclone <asal> <tujuan> [--with-db]

### Apache (optional, for `.htaccess`)

nginx remains the front door (HTTPS and tailnet restriction). Apache-type sites are served by Apache at `127.0.0.1:8080`, which cannot be reached from the network.

```
lab app install httpd              # install Apache from Homebrew (not started yet)
lab service start httpd            # start (stop | restart also exist)
lab site add blog ~/MacPanel/wwwroot/blog --apache [--php 8.4]
lab apache sites                   # list Apache vhosts
lab apache config                  # regenerate config and test syntax
```

## CLI PHP versions
```
lab php shims                       # install the php version picker (PATH block in ~/.zshrc, with backup)
lab php default [8.3]               # show or set the global CLI default
lab php which [folder]              # the version used in a folder and why
lab php status [--json]             # default, shim, and per-site web versions
```

## Temporary public access
```
lab app install cloudflared        # install Cloudflare Tunnel (no process of its own)
lab public on blog --ttl 120       # open the site to the public for 120 minutes (5-1440), prints a random address
lab public status [--json]         # active tunnels and their remaining time
lab public off blog                # close one site (or: lab public off --all)
```
A per-site loopback listener is created at `nginx/public/public-NAMA.conf` (outside `sites/`, so it does not show up as a site; `nginx.conf` gets one added include line, with a backup) and is removed automatically when the tunnel stops. System sites, proxies to internal services, and Apache sites are rejected.

The Apache config is generated by `lab` (do not edit it by hand; it will be overwritten). `--apache` cannot be combined with `--wordpress` or a proxy port. In the panel: Websites, Add site, check "Serve with Apache".
lab appinstall laravel|wordpress <nama> [--php 8.4] [--db mariadb|mysql]
```

## Databases
```
lab db create <nama> [--engine mariadb|mysql|pgsql]
lab db list
lab db sizes                                   # size of each database per engine (JSON, bytes)
lab db active [mesin] [bin|formula|version]   # active version of each database engine
lab db rehearse <mesin> <versi> [--json]      # major-version switch rehearsal on live data: READ-ONLY, the dump is deleted afterwards
lab docker app list                           # Docker app catalog and its status (JSON)
lab docker app versions <id>                  # selectable versions (releases and branches)
lab docker app inspect <id>                  # review image, ports, volumes, .env variable names before installing
lab docker app install <id> --ref <versi> [--accept-unverified]   # install; the flag is required for apps from outside sources
lab docker app source list|add <url>|sync <id>|remove <id>   # additional catalog sources from a Git repo
lab docker app remove <id> [--delete-data --yes]   # remove; data is kept unless --delete-data
lab service autostart docker on|off|status   # Docker (Colima) starts on its own at login/reboot; does not start/stop the VM
lab docker location status|move <internal|/Volumes/name>|forget-backup   # Docker data location; move = stop, copy, cmp, switch, start; old location kept as backup
lab db versions <mesin>                       # available and installed versions (JSON)
lab db install <mesin> <versi>                # install the target formula only, without replacing anything
lab db recover [mesin] [--yes]                # diagnosis (without --yes) or recovery of leftovers from a version switch that stopped midway
lab db upgrade <mesin> <versi> [--rehearse-only] --yes   # panel-guided flow: install, rehearse, then switch
lab db switch <mesin> <versi> [--dry-run] [--yes]   # major-version switch: freeze writes, copy, verify, swap service; failure = automatic rollback
lab db dump <nama> [--engine ...]
lab db restore <nama> [--engine ...] [--file <dump>]
lab db users <nama> [--engine ...]
lab db passwd <nama> [--engine ...]
lab db drop <nama> [--engine ...]
lab db passwd <nama> [--engine ...] [--password-stdin]   # project user password
lab db user list <db> [--engine ...]
lab db user add <db> <user> --privs ro|rw|all [--engine ...] [--password-stdin]
lab db user passwd|privs|remove <db> <user> [--engine ...]
lab db root-passwd --engine mariadb|mysql|pgsql [--password-stdin]
lab dbcfg get|set|slow mariadb|mysql|redis ...
lab redis password status|enable|disable
lab sys exposure
lab proxy status|enable|disable|purge
lab firewall status
lab firewall block <port> [--allow tailnet|none] [--dry-run]
lab firewall unblock <port>
lab firewall verify
lab uninstall [--level 1|2|3] [--backup-dir DIR] [--with-docker-tools] [--lang id|en] [--apply]
```
A password of your own choosing is read from stdin (`--password-stdin`), never through arguments. Without it, a random password is generated and printed once. The default `--engine` is `mariadb`. Ports: MariaDB 3306, MySQL 3307, PostgreSQL 5432.

## Runtimes (PHP, Node, Go, Python)
```
lab php list | install <ver> | remove <ver>
lab ext list <ver> | install|remove|enable|disable <ver> <nama>
lab ini get <ver> | set <ver> kunci=nilai
lab composer status | install | update | run <situs> <langkah>
lab runtime list | install | use | remove <alat> <versi>
```

## Local domain (`lab domain`)

```
lab domain status            # JSON: current suffix, sites, DNS, resolver, .env references (read-only)
lab domain check test        # JSON: suffix rating and the plan of new names (read-only)
lab domain set test --dry-run  # show the plan without changing anything
lab domain set test          # change the suffix; the old name stays served alongside (needs sudo)
lab domain set mycompany --accept-risk   # a suffix outside the suggested list, risk accepted
lab domain finish            # switch the old name off once every device has moved
lab domain rollback          # cancel an unfinished migration and restore the backup
```

The suffix is stored in `server/tld` (under the main folder). During the transition the old one is in `server/tld-old`. Each step's backup is in `backup/domain-<time>-set|finish` (mode 0700). `set` changes nginx, mkcert certificates, `dnsmasq.conf`, `/etc/resolver/<suffix>` and the panel origin; a failure midway restores everything. `sudo` is only for dnsmasq and `/etc/resolver`; from the panel the password is sent over stdin.

## Workers and cron

A replacement for Supervisor and crontab, run by launchd (runs after you log in on the Mac mini).

```
lab worker add <nama> --type php|node|python|cmd --dir <folder> --cmd "<perintah>" [--php 8.4] [--procs 2] [--env KUNCI=nilai]
lab worker add <nama> --type shell --dir <folder> --script-stdin     # script body is read from stdin
lab job add <nama> ... <salah satu jadwal>
lab job add <nama> --type url --url https://situs.lab/schedule/run --cron @hourly
lab worker|job list | status | restart | remove | logs
lab worker|job enable <nama>                                        # turn on one that is saved off (after a restore)
```

**Task types**

| Type | Content | Restrictions |
|---|---|---|
| `shell` | Multi-line zsh script, stored at `~/MacPanel/server/tasks/<nama>.sh` (readable only by you), run in the working folder | Unrestricted (pipes, redirects, variables). Max 20000 bytes. Through the panel it requires re-entering your password and is logged |
| `php`, `node`, `python` | A single command, e.g. `php artisan schedule:run` | The first program must match the type; no quotes, pipes, or `$`; inline code flags (`-r`, `-e`, `-c`) are rejected |
| `url` | Requests an `http(s)` address via curl (120-second limit) | No spaces or quotes |

**Cron job schedule** (choose one): `--every 5m` or `2h` (every N minutes or hours), `--at 03:00` (daily), or `--cron "<5 columns>"`.

`--cron` uses the format `minute hour day-of-month month day-of-week`, with `*`, lists `1,15`, ranges `8-17`, steps `*/10` or `8-17/2`, and short names (`mon-fri`, `jan`). Aliases: `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly`, and `@reboot` (at login). Examples: `*/15 8-17 * * 1-5` (every 15 minutes during working hours), `0 3 1 * *` (the 1st at 03:00).

Two limits are deliberately rejected, not silently translated, because launchd differs from cron:
- Day-of-month **and** day-of-week must not both be restricted (cron uses OR, launchd uses AND).
- Expressions that expand to more than 500 schedule entries are rejected; make the minutes or hours less frequent.

The time zone follows the Mac mini. The `lab job list` output separates schedule and command with a tab.

**Suggestions for Laravel projects**

```
lab laravel detect      # JSON: Laravel projects in nginx and scheduler/worker suggestions (read-only)
```

In the **Workers and cron** menu, the **Laravel projects** card uses the output of this command. A project is recognized from an nginx site whose `root` is a `public/` folder under `~/MacPanel/wwwroot` and which has `artisan`. Suggestions are built from the project's contents, not guesses:

| Part | Suggested when | Not needed when |
|---|---|---|
| Scheduler (cron `php artisan schedule:run` every minute) | The code has scheduled tasks (`$schedule->command(...)` in `app/Console/Kernel.php` or `Schedule::command(...)` in `routes/console.php`; commented-out lines are not counted) and no cron job exists yet | There are no scheduled tasks |
| Queue worker (`php artisan queue:work`, or `horizon` if `laravel/horizon` is installed) | `QUEUE_CONNECTION` is not `sync`/`null` **and** some code dispatches jobs (`ShouldQueue`, `dispatch`) | `QUEUE_CONNECTION=sync` (jobs run immediately in the request), or no code dispatches jobs |

If the code dispatches jobs but `.env` has no `QUEUE_CONNECTION`, the status is **Check**. Only the `QUEUE_CONNECTION` value is read from `.env`. The **Create scheduler** / **Create worker** buttons open a dialog showing the name, folder, command, and schedule before creating (using the same `lab job add` / `lab worker add`); **Create anyway** is also available for items that are not suggested. Nothing is created automatically.

## Apps and Docker

```
lab appinstall go|python|nextjs <nama> [--runtime <versi>] [--port <port>]
lab docker status|overview|stats
lab docker container start|stop|restart|remove|logs <nama>
lab docker image pull|remove <ref> | prune
lab docker compose list | up|down|ps|logs <proyek>
```

## Services and apps
```
lab service list
lab service start|stop|restart|logs <nama>
lab app install|remove <nama>
lab nginx test | reload
```

## Reinstall and restore
```
lab setup check [--json]                     # check every piece; exit code 1 when the panel cannot be used
lab setup agents | certs | workers           # backup schedule and log rotation | missing certificates | workers saved by uninstall level 2
lab setup db mariadb|mysql|pgsql             # install one database on loopback; existing data is not overwritten
lab setup stack [--php 8.4,8.5] [--db ...] [--yes]   # PHP, database, Redis, Composer, runtimes; without --yes only a plan
lab restore plan [backup] [--json]           # compare a backup with this Mac (read-only)
lab restore packages [backup] [--casks] [--yes]      # install packages from the manifest
lab restore db <engine> [backup] [--yes]     # load a dump, only into an engine that is still empty
lab restore list | check | show [backup]     # backups on every disk | verify and read the contents | contents and results (JSON)
lab restore apply [backup] --sites ... --dbs ... --tasks ... [--key-stdin] [--no-build] [--yes]   # restore the selection; without --yes only a plan
```
Add `--lang en` for English output. The full steps are in the chapter Reinstalling MacPanel.

## Backups and updates
```
lab backup run | list | prune | delete | ls | extract
lab backup config                            # schedule and retention
lab backup loc list|set|move|forget           # single backup location (internal or /Volumes/<disk>), move old backups
lab backup dest status|set|clear              # offsite destination (--dir /Volumes/<disk>/...) and age public key (--age-recipient age1...)
lab update check [--json]                    # grouped: runtimes, services, apps, tools, libraries, panel
lab update plan <target> [--json]            # plan (read-only): requested, dependents upgraded along, pins removed temporarily, services restarted, skipped
lab update apply <paket> [--allow-pinned] [--allow-major] [--no-backup] [--dry-run]   # target: formula, mise:<alat>, npm:<aplikasi>, lib:all; --allow-major for npm (data backed up), CLI tools, and libraries skipped only for a major version; exit code 3 = partial success
lab update auto status|preview [--json]      # automatic updates: state, or how each update is judged right now (read-only)
lab update auto on|off|set [--mode install|notify] [--every weekly|daily] [--day sun..sat] [--time HH:MM]   # off by default; on installs the LaunchAgent, off removes it
lab update auto ack                          # continue after a failure
lab update inventory [--json]                # every installed Homebrew package: type, pin, used by, outdated, removable/lock reason (read-only)
lab pkg remove <name> [--cask] [--json]      # plan to remove one CLI tool or Mac app: size, orphaned libraries, Brewfile line (read-only)
lab pkg remove <name> [--cask] --yes         # run: checks repeated, brew uninstall without --force/--zap, then the Brewfile line is removed (backup .bak-<time>)
lab pkg autoremove [--json]                  # preview unused libraries (brew autoremove --dry-run) with sizes
lab pkg autoremove --yes --expect <code>     # run; refused when the list changed or contains a package MacPanel uses
lab update apply newver:mise:<alat>@<seri>   # install a new series side by side (node@28, python@3.15); default unchanged
lab update apply newver:php:<seri>           # new PHP series (e.g. 8.7): the old series is moved to php@X.Y, all FPMs side by side
lab update pin <formula> [--off]             # hold a Homebrew formula (e.g. composer) so it does not jump to a new major version
lab php rotate [--dry-run]                   # move the old PHP series from the php formula to php@X.Y (side by side)
```

## System
```
lab sys procs [--all] | disk | security | docker | dns | stats | kill | hw | ssd | net [--dns-name nama]
```


## Disk space and memory (`lab clean`, `lab mem`)

Also available in the panel: **System → Disk space** and **System → Memory**.

- `lab clean scan`: measures the catalog of known locations, plus the direct subfolders of `~/Library/Caches` and `~/.cache` that are discovered automatically (new apps are detected without code changes), then saves the result. Read-only.
- `lab clean last`: shows the most recent analysis result.
- The catalog also has **All Docker build cache** (Careful tier; can free several GB, the next build is slower) and **Old Homebrew package versions** (same as `brew cleanup`). Both are measured before deletion; Docker must be running.
- `lab clean run <id> [<id> ...]`: **previews** what would be cleaned. Add `--apply` to actually delete. Entries at the Careful level also need `--confirm-careful`. Detected caches of the Review class need `--confirm-review`; the Locked class (Apple system caches, apps that are currently running, not fully readable) is never deleted.
- `lab clean whitelist list|add <id>|remove <id>`: the **protection** list. A protected entry is never cleaned, even if selected or named directly in `lab clean run` (it is skipped with the reason "protected"). Only entries that can be deleted can be protected (a "shown only" entry is never deleted anyway). In the panel: a **Protect** button on every row. A protection file (`clean-whitelist.json`, mode 0600) that is corrupt or unreadable **stops** cleanup instead of being treated as empty; fix or delete that file.
- `lab clean history [--limit N]`: the history of real cleanups (previews are not recorded) with the total space freed. Only entry ids, sizes and skip reasons are stored, never file paths; the last 200 records are kept. In the panel: the **Cleanup history** card.
- Deletion safeguards: an entry folder too close to the disk root, or equal to the home folder, is refused before its size is even measured, and every child is re-checked right before it is deleted. A symlink only loses the link, never its target.
- `lab clean installers scan` and `lab clean installers trash <id> [<id> ...] [--apply]`: find old installers (`.dmg`, `.pkg`, `.mpkg`, `.iso`, `.xip`) in `~/Downloads` and `~/Desktop` (one subfolder level) and **move them to the Trash** (not a permanent delete; restore by hand from the Trash, Finder's "Put Back" is not available). Symlinks, hidden files and files modified less than 10 minutes ago are left out. The command only accepts **ids** from `scan`, never paths; `trash` re-scans and re-checks right before moving. A folder macOS does not let the panel read is reported, not treated as empty. In the panel: the **Old installers** card.
- `lab clean apps scan|last` and `lab clean apps remove <id> [<id> ...] [--apply]`: moves your macOS apps to the **Trash** (a rename, not a permanent delete) together with leftovers that are safe to recreate, **without `sudo`**. The scan reads top-level `*.app` in `/Applications` and `~/Applications` (bundle id from `Info.plist`) and saves its result in `~/.config/macminiops/clean-apps.json` (0600). Each app has a status: **can be removed**, **needs admin** (not yours or the parent folder is not writable, for example App Store apps), **protected** (`com.apple.*` and apps this machine depends on: Hermes, RustDesk, Tailscale, Cloudflare), **running**, **processes unchecked** (the process list could not be read, so everything counts as unsafe), or **cannot read** (broken `Info.plist`). Only removable apps can be selected, at most 10 at a time. Moved: the app and the leftovers of that bundle id in `Library/Caches`, `Library/Saved Application State`, `Library/HTTPStorages` and `Library/WebKit`. **Kept and only reported** (personal data and settings): `Application Support`, `Preferences`, `Containers` and a LaunchAgent with the same label. The client only sends ids (`ap:` plus 12 hex characters from a hash of the path); `remove` scans again and re-checks right before acting (not a symlink, same bundle id, not running). The reported size counts only what was really moved. Finder's "Put Back" is not available; restore by moving the app from the Trash back to the Applications folder. In the panel: the **Applications** card; moving asks for a typed confirmation word and a password re-check.
- `lab clean agents scan` and `lab clean agents disable|trash <id> [<id> ...] [--apply]`: your own scheduled jobs (LaunchAgents) in `~/Library/LaunchAgents` whose **program no longer exists** ("orphaned"), so they fail every time they are due. A job is orphaned only when its program is an absolute path that is really gone; a plist without `Program`/`ProgramArguments`, with a relative path, or unreadable is marked **cannot tell** and never acted on. Labels `com.macminiops.*` (our own infrastructure) and `com.apple.*` are **protected**. `disable` stops the job (`launchctl bootout`) then renames the file to `.plist.disabled` (launchd ignores it; rename it back and log in again to enable it). `trash` stops it then moves the file to the Trash. The client only sends ids (`la:` plus 12 hex characters from a hash of the label), and the action re-checks right before acting (not a symlink, program still missing). Without `--apply` it is a preview only. No `sudo`.
- `lab clean optimize scan` and `lab clean optimize run <id> [<id> ...] [--apply]`: user-level maintenance tasks, all opt-in with no `sudo` or network access. There are two: `op:saved-state` (delete `*.savedState` folders in `~/Library/Saved Application State` unchanged for 30 days or more; skipped when the app seems to be running or the process list cannot be read) and `op:ql-cache` (reset the Quick Look thumbnail cache through `qlmanage -r cache`; the reported size is the real difference before and after, including 0). Tasks that need `sudo` or cut the network (flushing DNS or routes, Spotlight reindex, font cache) are intentionally absent. In the panel: the **Maintenance** and **Scheduled jobs (LaunchAgents)** cards; every action asks for a typed confirmation word and a password re-check.
- `lab clean purge scan|last` and `lab clean purge run <id> [<id> ...] [--apply]`: delete the **`node_modules`** (its parent has a `package.json`) and **`vendor`** (its parent has a `composer.json`) folders of **inactive** projects, which can be installed again from the lockfile (`npm install`, `composer install`). The search takes at most 60 seconds from the home folder (depth 6; `~/Library`, hidden folders, `~/MacPanel`, symlinks and other devices are skipped) and saves its result in `~/.config/macminiops/clean-purge.json` (0600). A folder can only be deleted when **all** conditions hold, and when unsure it counts as not met:
  - the project has a lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock(b)`, or `composer.lock`);
  - it is **not served by nginx**: a `root` or `alias` in the nginx configuration (including disabled sites) and all of `~/MacPanel`; if the configuration cannot be read, everything counts as served;
  - it is **not used by a process**: no process has its working directory (cwd, read through `lsof`) inside the project; if the process list cannot be read, everything counts as in use. A process whose working directory is a parent folder (for example `~`) does not block;
  - it is **inactive for 30 days**: no change to the project folder, its top-level entries, the lockfile, or `.git` (changes inside `node_modules`/`vendor` do not count).

  The client only sends ids (`pg:` plus 12 hex characters from a hash of the relative path), never a path. `run` searches again, acts only on ids with an eligible status, and re-checks right before deleting (not a symlink, under the home folder, correct name and manifest, lockfile still there). Without `--apply` it is a preview only. Deletion is **permanent** but only for the dependency folder: project files and the lockfile are not touched, and a symlink inside is removed as a link only. Skip reasons: `served`, `running`, `procs`, `nolock`, `recent`, `gone`, `changed`. A real run is recorded in the cleanup history (only ids and sizes), and deleted folders are struck from the saved search result. In the panel: the **Project dependencies** card (each folder's status is written out; ineligible ones cannot be ticked); removing asks for a typed confirmation word and a password re-check.
- `lab clean large scan` and `lab clean large last`: find large files (200 MB and up) in the home folder, at most 60 seconds, top 50, and save the result (JSON, `~/.config/macminiops/clean-large.json`, 0600). **Read-only**: nothing is deleted or moved. Sizes are the space really used on disk (not the apparent size, so sparse files do not mislead). `~/Library`, the Trash, symlinks and folders on other devices are skipped. If time runs out the result is marked incomplete; folders macOS refuses are reported. In the panel: the **Large files** card (path, size, last modified, **Copy path** button). Names containing a long run (40+ alphanumeric characters, for example a `.git/objects/pack` hash) are masked by the panel's secret filter and their rows have no copy button; find those files in Finder by size.
- `lab sys vol scan /Volumes/<name>` and `lab sys vol last`: measure usage per top-level folder of one mounted external disk together with files of 200 MB and up (up to 180 seconds, read only), saved per disk under `~/.config/macminiops/vol-scan/` (0600). The path is refused unless it is an external disk that is mounted now. `last` prints all saved results (JSON).
- `lab sys drive list`: every physical external disk that is plugged in with its volumes, mounted or not (JSON; from `diskutil list -plist external physical` and `diskutil info -plist`). `lab sys drive check <id> [--eject]`: whether the volume (or its whole physical disk) is safe to release: running Docker, running backup, open files (JSON). `lab sys drive mount <id>`, `lab sys drive unmount <id> [--force]`, `lab sys drive eject <id> [--force]`: mount, unmount (the disk stays connected), or eject its physical disk; no sudo, `--dry-run` only prints the commands. `<id>` is a volume identifier such as `disk5s1` and must belong to a physical external disk; internal disks are refused. `--force` only skips open files, never a running Docker or backup.
- `lab mem top`: a memory summary, the biggest consumers per service, and saving suggestions.
- `lab mem swap`: swap used and total, free RAM, memory pressure as macOS reports it, and up to 8 processes holding the most compressed/swap memory (the `top` CMPRS column, 20 MB and up) with their type: panel service (child processes merged), app, macOS, or root background process. Read only, no sudo (JSON).

Three levels, set by the catalog in code (not a free path taken from input):

| Level | Contents | Handling |
|---|---|---|
| Safe | automatically regenerated caches (Go, Homebrew, npm, pnpm, pip/uv, Composer, node-gyp, golangci-lint, npm proxy cache, Trash, old rotated logs) | can be selected directly; the contents are deleted, the folder itself stays |
| Careful | one-off folders in `backup/` (`migrasi-*`, `unduh-mac`, `pre-macpanel-*`); Colima image cache (used to rebuild the VM boot disk; Colima does not re-download it by itself) | one at a time; in the panel the folder name must be retyped |
| Shown only | Hermes data, Documents, sites, database data, regular backups, Docker data, Applications | never deleted |

Safety rules:
- An entry is skipped if the related process is running (e.g. `go`, `brew`, `npm`).
- Symlinks are never followed out of the entry's path.
- Sizes that cannot be read (macOS permissions) are marked "partial", not guessed.
- macOS system parts that need Full Disk Access are not counted.
- Deleting from the panel requires password re-verification and is logged in Activity. An API token must not trigger deletion.

Memory: macOS uses free RAM as a file cache, so a high "used" figure does not necessarily mean a problem. Look at **memory pressure** and swap. Saving suggestions only mention running optional services and PHP-FPM versions not used by nginx (site sockets and snippets such as Adminer are mapped to their versions).


## Tailscale (`lab tailscale`, `lab uninstall --level 4`)

From outside your home, the panel and SSH are reached through Tailscale, so Tailscale is treated separately from levels 1-3.

- `lab tailscale status`: installed or not, system daemon, and tailnet status. Read-only.
- `lab tailscale devices`: devices on the tailnet (name, OS, Tailscale IPs, online) as JSON. Read-only; the panel uses it to name session IPs and for the list of devices allowed to open the panel.
- `lab tailscale install`: an installation plan (Homebrew package + a system daemon that runs from boot). Add `--apply` to execute. `sudo` steps are called per step with fixed commands. Logging in to the tailnet (`tailscale up`) opens a browser and **you must do it yourself**; it is never run automatically.
- `lab tailscale start|stop|restart --apply`: starts, stops, or restarts the daemon (a system service, needs sudo). `lab tailscale down --apply`: leaves the tailnet without stopping the daemon. Without `--apply` it is only a plan. `stop` and `down` cut off remote access, so they refuse to run from an SSH session that comes through the tailnet unless `--allow-remote-cut` is given.
- Logging in to the tailnet (`tailscale up`) opens a browser and is never run automatically.
- `lab uninstall --level 4`: removes **only** Tailscale (stop the daemon, delete the package). The panel, sites, databases, backups, and `/etc/resolver` are unchanged. Without `--apply` it is only a plan.

Level 4 safeguards: remote access ends afterwards, so the command refuses to run from an SSH session that came in through the tailnet (the session would drop midway) unless `--allow-remote-cut` is given, and asks you to retype the machine name. The device stays listed in the Tailscale admin console until you delete it there. The app version (not Homebrew) is removed through Finder.

## List filters in the panel

Pages with lists have filter tabs above the list with a count on each tab; empty tabs are hidden. Websites: type (PHP, Proxy, Static, Custom) plus System and Paused. Apps: service group, Not running, Optional. Databases: engine. Workers and cron: status. Backups: age. Docker: container status. Activity: server-side search shortcuts (Failed, Queued, Running, Login, and the like). Filters and the search box work together.
