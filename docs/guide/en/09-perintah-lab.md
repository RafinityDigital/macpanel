# macpanel commands

`macpanel` is the Terminal command the panel uses behind the scenes. You can also use it directly. All commands reject invalid arguments and are safe to repeat.

`lab` is the old name of the same command, and it ended in version 1.13.0: it runs nothing, only says the new name, and exits with code 1. Change `lab` to `macpanel` in your scripts; the commands after it stay the same. Workers and cron jobs that still call `lab` fail since that version. They are named on the Overview and on the **Workers and cron** page, with the line, and in Terminal by `macpanel setup old-name`; they are never changed for you. When `lab` on your Mac belongs to another program, MacPanel does not touch it.

## Short commands

```
macpanel                     # version, whether the panel runs, the problems there are, and its address
macpanel open [page]         # open the panel in the browser, for example macpanel open backup
macpanel update              # show the new version, ask, then install it; --check only looks, --yes does not ask
macpanel restart             # restart the panel; sites and databases are not touched
macpanel logs [-f]           # the panel log; -f keeps showing new lines
macpanel version
macpanel help
```

- When the panel is down, `macpanel` still answers, names `macpanel restart`, and exits with code 1.
- `macpanel restart` waits for the jobs of the panel that are running, 10 minutes at most.
- These short commands use the language of macOS. To choose it yourself: `MACPANEL_LANG=id` or `MACPANEL_LANG=en`.
- Nothing waits for an answer in a script: `macpanel update` without `--yes` only shows the versions and exits with code 1.
- When your Mac already has a `macpanel` command from another program, the installer does not replace it and tells you. MacPanel's own is `~/MacPanel/server/scripts/macpanel`.

## For all commands

- The full list of commands and options: `macpanel --help` and `macpanel <command> --help`.
- Version: `macpanel --version` names the version of the code in `~/MacPanel/server/panel`, and `~/MacPanel/server/panel/panel version` that of the panel program. They differ when new code was fetched but not installed yet.
- Exit codes: 0 success, 1 failure, 2 invalid arguments, 3 partial success (for example when only some packages were updated, or a database is missing from the backup). Any other code also means failure, and the message says why.
- Covered in other chapters: `macpanel proxy` in Apps and services; `macpanel warp`, `macpanel egress`, `macpanel tun`, `macpanel webrtc`, and `macpanel doh` in Proxy and Cloudflare WARP.
- Some commands in `--help` are called by LaunchAgents or by other commands and are not meant to be used directly, for example `guard`, `tick`, `serve`, and `macpanel apache site-add`.

## Uninstall

`macpanel uninstall` removes MacPanel and, if requested, its bundled apps. Without `--apply` it only prints a plan and changes nothing, so always review the plan first.

```
macpanel uninstall --level 1                      # plan: panel only
macpanel uninstall --level 2                      # plan: + apps stopped (packages and data stay)
macpanel uninstall --level 3 --backup-dir ~/Backups-macpanel   # plan: everything
macpanel uninstall --level 1 --apply              # execute
```

- The plan prints exactly what is removed, followed by the list "Still there after this level". Add `--lang en` to print the plan, questions, and errors in English; the panel adds it for you when it is set to English.
- Run as a regular user; `sudo` is called per step and asks for your password. The panel only displays the command (bottom of Settings) and does not run it.
- Uninstalling is refused while a firewall change is waiting to be kept.
- If all-apps mode (TUN) is installed, you run the first step of levels 1 to 3 yourself: `sudo /bin/bash /Library/MacPanelTun/remove.sh`. While `/Library/MacPanelTun` exists nothing is removed, so the Mac can't lose its internet connection.
- Levels 1 to 3 never touch Tailscale (see level 4 and `macpanel tailscale` below), Homebrew itself, and toolchains (mise, go, node, composer).

### Level 1: the panel only
- **Removed**: the panel LaunchAgent, the menu bar app, the `panel.lab` site in nginx, the npm proxy, the daily backup, every proxy connection (WARP, mihomo, `com.macminiops.proxy.*`), encrypted DNS, the root firewall helper, the panel encryption key in Keychain, and the panel cache and logs.
- **Stays**: your other sites, databases, apps, workers, cron jobs, logrotate, and port blocks. The nginx configuration, certificates, and `.lab` DNS are not removed, so sites are still served after nginx or the Mac restarts.
- **Safeguards**: macOS proxy and DNS settings are restored first; if they still point to MacPanel, the process stops before the connections are removed. If nginx rejects its configuration once the panel site is gone, that site is put back and the uninstall stops. A copy of the panel site is kept at `~/MacPanel/server/nginx/panel.conf.bak-<time>`.
- **Installing the panel again**: run `./install.sh` from `~/MacPanel/server/panel`. The nginx configuration and the list of devices allowed to open the panel are used again. The 2FA encryption key is deleted too, so for every account with 2FA run `~/MacPanel/server/panel/panel user 2fa on <name>`.

### Level 2: the apps too
Everything in level 1, plus:

- nginx, PHP-FPM, databases, Redis, Mailpit, Netdata, dnsmasq, Colima, 9router, Kuma, and logrotate are stopped and no longer start at login. Packages and data stay. If dnsmasq is locked, `/Library/MacPanelDNS` is deleted too.
- Workers and cron jobs are stopped after their definitions are copied to `~/MacPanel/server/saved-agents`.
- The `nginx.conf` link to `~/MacPanel` is removed and the Homebrew default restored.
- Port blocks are removed, so ports that were blocked are open to the home network again.

### Level 3: packages and data too
Everything in level 2, and then the bundled Homebrew packages, database data, the mkcert CA, `~/.config/macminiops`, and `~/MacPanel` are deleted.

- Before anything is deleted, a final backup is made to a folder **outside** `~/MacPanel` and verified (hash and archive readability). If there is not enough free space or the verification fails, nothing is deleted.
- You must retype the machine name (or `--confirm-host NAME`); `--yes` does not skip this confirmation.
- Databases that MacPanel did not install are not in the backup, so their data is not deleted. Your own files in `~/MacPanel` that the panel did not create are left alone too. The plan names both.
- `cloudflared` is left in place when you have a tunnel of your own outside MacPanel, for example for SSH.
- Docker tools (`colima`, `docker`, `docker-compose`, `lima`) are **not** removed unless you add `--with-docker-tools` or answer yes when asked; you may be using them outside the panel.
- The final backup folder contains `config.tar.gz`, which holds credentials; store it carefully (permissions 0600).

## Closing a port to the home network

`macpanel firewall` uses the built-in macOS firewall (pf) to reject incoming connections to a single port from other devices on the LAN. The service keeps running; only the inbound path is closed.

```
macpanel firewall block 8080 --dry-run   # see the steps, without changing anything
macpanel firewall block 8080             # close (loopback and Tailscale still allowed)
macpanel firewall block 8080 --allow none  # close, only loopback allowed
macpanel firewall status                 # list blocked ports and which are active in the kernel
macpanel firewall verify                 # proof that the rule is really active in the kernel
macpanel firewall unblock 8080           # reopen
macpanel firewall install                # install the helper ONCE (sudo); afterwards no sudo
macpanel firewall block 3000 --allow none --revert-after 60   # automatically revert in 60 seconds unless confirmed
macpanel firewall confirm                # keep a change that is waiting for automatic revert
```

- **One-time installation**: `macpanel firewall install` asks for the `sudo` password once in Terminal, then installs a small root-owned helper. From then on `block`, `unblock`, and the panel buttons no longer need `sudo`. From the panel, enter the Mac login password in the firewall card: the panel passes it via stdin to the same command (only that command), without storing or logging it; wrong attempts are limited to 5 per 10 minutes. If that card says the helper is older than the panel, reinstall it the same way; your rules are kept.
- **Removing the helper**: `macpanel firewall uninstall` (or **Remove helper and all rules** on the same card) removes the helper and all rules without `sudo`, so blocked ports are open again. Without the helper, `block` and `unblock` still work in Terminal and ask for `sudo` at each step.
- **Helper limits**: it only changes the port list (block from LAN or block entirely), accepts no other commands, and only answers the user who installed it. The panel itself holds no root privileges.
- **Safeguards**: port 22 (SSH) cannot be blocked. Important ports (53, 80, 443, 9100, 9101, 41641) may only be blocked from the LAN, not entirely. A full block through the panel is automatically reverted after 60 seconds unless confirmed, so you do not lock yourself out.
- Rules are reloaded automatically at boot by a LaunchDaemon. At boot, the port is closed first and then **waits for Tailscale with no time limit**; as soon as Tailscale is ready, the Tailscale allowance is applied automatically. Changes to the port list are loaded right away, without restarting the Mac.
- The existing pf configuration is backed up (`.bak.<time>`) and the rule syntax is tested before replacing it.
- Testing from this Mac through the LAN IP does not prove the port is closed (local connections go through loopback). Test from another device on the same network.

## Websites
```
macpanel site add <name> <folder|port> [--php 8.4] [--wordpress] [--apache] [--build]
macpanel site new <name> [--php 8.4] [--apache]   # new folder with a sample page
macpanel site clone <name> <url> [--branch main] [--php 8.4|none]   # from a git repository
macpanel site folders                             # folders in wwwroot that are not a site yet (JSON)
macpanel site list | remove <name> [--delete-folder [--permanent]]
macpanel site replaced list                       # folders deleted together with their site
macpanel site replaced restore|purge <id>         # bring back / delete for good
macpanel site enable|disable <name>               # activate / pause
macpanel site cert <name>                         # reissue the certificate
macpanel preview list [<site>]                   # test copies, one per Git branch
macpanel preview branches|check <site>           # branches in its repository / whether a copy can be made
macpanel preview create <site> --branch <branch> --data copy|empty [--uploads]
macpanel preview update|refill|keep|remove <copy>
macpanel preview net <copy> --for 1h|8h|always|off   # outgoing connections
macpanel preview settings <site> [--auto on|off] [--steps a,b]
macpanel siteclone <source> <target> [--with-db]   # keys for email, payments, and other outside services are emptied in the .env of the copy
macpanel appinstall laravel|wordpress <name> [--php 8.4] [--db mariadb|mysql]
macpanel appinstall go|python|nextjs <name> [--runtime <version>] [--port <port>]
macpanel deploy info <name>                       # deploy steps available for this site
macpanel deploy run <name> <step,step>
macpanel deploy history <name>                    # earlier deploys; <- means it can still be undone
macpanel deploy rollback <name> <id>              # code and build output go back to before that deploy
macpanel deploy restore-db <name> <id>            # the database goes back to its contents of before the migrations
macpanel deploy key [--create] [--site <name>]    # public key to paste into a private repository
macpanel deploy host <host> [--accept SHA256:...] # git server fingerprint: look, then accept
macpanel deploy use-key <name> deploy|account     # the key git pull uses for this site
macpanel laravel status <name>                    # setup steps that are done and not done (JSON)
macpanel laravel setup <name> [--db mariadb|mysql|pgsql]
```

### WAF, error pages, and maintenance mode
```
macpanel pages status [<site>]
macpanel pages maintenance <site> on|off [--note "Back at 10:00"]
macpanel pages set <site> 403|404|502|503 < page.html   # an error page of your own
macpanel pages show|reset <site> 404               # print it / back to the built-in page
macpanel waf status [--json]                       # the rules of each site and the block list
macpanel waf install                               # set up, or renew when a site is not covered yet
macpanel waf site <name> --mode log|block|off [--rate 10] [--login on|off]
macpanel waf ip block|allow|remove <ip or range> [--site <name>] [--note "..."]
macpanel waf rule add|remove ua|path|country --value <value> [--only] [--site <name>] [--note "..."]
macpanel waf auto set [--on|--off] [--limit 10|20|50]   # automatic blocking; --off also lets in everything it is blocking
macpanel waf auto set --home on|off                # do not block the internet connection of this home; off also deletes the stored address
macpanel waf auto look                             # ask Cloudflare for the internet address of this home now
macpanel waf auto release <ip>                     # lift one automatic block
macpanel waf test <site> --json                    # send harmless examples of attacks to your own site
macpanel waf lists status [--json]                 # Known bad addresses: sources, how many, and when they were updated
macpanel waf lists set [--on|--off] [--sources spamhaus,cins]
macpanel waf lists update                          # 1 hour after the last download at the earliest
macpanel waf body status [--json]                  # the check of form contents: whether it runs, and the choice of each site
macpanel waf body set <site> off|log|block
macpanel waf body found [--json] [--limit N] [<site>]   # what was found, the newest first
macpanel waf body allow|revoke <site> --page <page> [--rule <number>] [--field <field>]   # without --rule: everything on that page
```
`--mode` is only about requests that look like an attack; the block list always applies. Without `--site` an entry holds for all sites, and `remove` takes away only the one for all sites. An entry with `--site` wins on that site and is removed with the same `--site`.

### Apache (optional, for `.htaccess`)

nginx remains the front door (HTTPS and Tailscale restriction). Apache-type sites are served by Apache at `127.0.0.1:8080`, which cannot be reached from the network.

```
macpanel app install httpd              # install Apache from Homebrew (not started yet)
macpanel service start httpd            # start (stop | restart also exist)
macpanel site add blog ~/MacPanel/wwwroot/blog --apache [--php 8.4]
macpanel apache sites                   # list Apache vhosts
macpanel apache config                  # regenerate config and test syntax
```

The Apache config is generated by `macpanel` (do not edit it by hand; it will be overwritten). `--apache` cannot be combined with `--wordpress` or a proxy port. In the panel: **Websites > Add site**, tick **Serve with Apache**.

## Public access
```
macpanel app install cloudflared        # install Cloudflare Tunnel (no process of its own)
macpanel public on blog --ttl 120       # open the site to the public for 120 minutes (5-1440; 0 = no limit), prints a random address
macpanel public on blog --no-isolate    # open it without turning on its isolation; also for public fixed
macpanel public ttl blog 480            # change its time limit, counted from now (0 = no limit); the address stays
macpanel public resume                  # turn access without a limit on again after the Mac restarts (the panel does this itself)
macpanel public https blog on           # visitors over http are sent to https (default); off = http is allowed too
macpanel public status [--json]         # active tunnels and their remaining time
macpanel public off blog                # close one site (or: macpanel public off --all)
macpanel public check blog --json       # what to fix before the site is opened
macpanel public auth blog on            # ask for a password at the public address only; needs a user on the Access tab
macpanel public attack on blog --for 1h # Under attack: 1h, 6h, 24h, or manual (until it is turned off)
macpanel public attack off blog
macpanel public attack free blog --set /api,/webhook   # excluded addresses; --set "" clears them, without --set shows them
macpanel public attack status           # which sites have it on, and until when
macpanel public emergency maint         # the maintenance page at all public addresses
macpanel public emergency cut           # cut off all public addresses
macpanel public emergency off           # open them again
macpanel public emergency status --json # the level, and the addresses that are open
```
A per-site loopback listener is created at `nginx/public/public-NAME.conf` (outside `sites/`, so it does not show up as a site; `nginx.conf` gets one added include line, with a backup) and is removed automatically when the tunnel stops. System sites, proxies to internal services, and Apache sites are rejected.

### Isolation of a site
```
macpanel isolate status [--json] [blog]  # which sites are isolated
macpanel isolate on blog [--trial]       # isolate the site, its workers and its cron jobs; --trial = the first 7 days only note
macpanel isolate off blog                # turn it off; what you allowed is kept
macpanel isolate denied blog             # what was refused
macpanel isolate allow blog read|write <folder>   # allow one folder
macpanel isolate allow blog port 6379    # allow one port on this Mac
macpanel isolate revoke blog read|write|port <value>  # withdraw it
```
When something cannot run isolated, `on` puts everything back. What it does and its limits are in the Website chapter, "Isolation of a site".

## Databases
```
macpanel db list
macpanel db sizes                                  # size of each database per engine (JSON, bytes)
macpanel db create <name> [--engine mariadb|mysql|pgsql]
macpanel db dump <name> [--engine ...]
macpanel db restore <name> [--engine ...] [--file <dump>] [--events-off]   # only into an empty database; --events-off: schedules (EVENT) are created switched off
macpanel db drop <name> [--engine ...]
macpanel db creds <name> [--engine ...]            # project user credentials (prints the password)
macpanel db passwd <name> [--engine ...] [--password-stdin]   # change the project user's password
macpanel db user list <db> [--engine ...]
macpanel db user add <db> <user> --privs ro|rw|all [--engine ...] [--password-stdin]
macpanel db user passwd|remove <db> <user> [--engine ...]
macpanel db user privs <db> <user> --privs ro|rw|all [--engine ...]
macpanel db root-passwd --engine mariadb|mysql|pgsql [--password-stdin]
macpanel db login mariadb|mysql|pgsql [--password-stdin]   # store the administrator password that was changed outside the panel; tried first, the server does not change
macpanel db slow mariadb|mysql|pgsql [--json]           # slowest queries, values masked
macpanel db slow mariadb|mysql|pgsql on|off|clear [--yes]   # the recording; --yes when it needs a restart or deletes the list
macpanel db slow pgsql grant --yes                      # make the panel's account an administrator of PostgreSQL, so that the list can be read
macpanel db slow mysql clear-log --yes                  # delete the slow query log file of MySQL and its archives
macpanel dbcfg get|set mariadb|mysql|redis ...
macpanel redis info | scan [pattern] | get <key> | del <key> [--db N]
macpanel redis password status|enable|disable
```
A password of your own choosing is read from stdin (`--password-stdin`), never through arguments. Without it, a random password is generated and printed once; `db login` asks for it in Terminal. The default `--engine` is `mariadb`. Ports: MariaDB 3306, MySQL 3307, PostgreSQL 5432.

### Switching engine versions
```
macpanel db active [<engine>] [bin|formula|version]   # active version of each database engine
macpanel db versions <engine>                      # available and installed versions (JSON)
macpanel db install <engine> <version>             # install the target formula only, without replacing anything
macpanel db rehearse <engine> <version> [--json]   # rehearsal on a copy of the data; the original is only read
macpanel db upgrade <engine> <version> [--rehearse-only] [--yes]   # the flow the panel uses: install, rehearse, then switch
macpanel db switch <engine> <version> [--dry-run] [--yes]   # freeze writes, copy, verify, swap the service; failure = automatic rollback
macpanel db recover [<engine>] [--yes]             # diagnosis, or recovery (--yes) when a version switch stopped midway
```

## CLI PHP versions
```
macpanel php shims                       # install the php version picker (PATH block in ~/.zshrc, with backup)
macpanel php default [8.3]               # show or set the global CLI default
macpanel php which [folder]              # the version used in a folder and why
macpanel php status [--json]             # default, shim, and per-site web versions
```

## Runtimes (PHP, Node, Go, Python)
```
macpanel php list | install <ver> | remove <ver>
macpanel ext list <ver> | install|remove|enable|disable <ver> <name>
macpanel ini get <ver> | set <ver> key=value
macpanel composer status | install | update | run <site> <step>
macpanel runtime list | install | use | remove <tool> <version>
```

## Local domain (`macpanel domain`)

```
macpanel domain status            # JSON: current suffix, sites, DNS, resolver, .env references (read-only)
macpanel domain check test        # JSON: suffix rating and the plan of new names (read-only)
macpanel domain set test --dry-run  # show the plan without changing anything
macpanel domain set test          # change the suffix; the old name stays served alongside (needs sudo)
macpanel domain set mycompany --accept-risk   # a suffix outside the suggested list, risk accepted
macpanel domain finish            # switch the old name off once every device has moved
macpanel domain rollback          # cancel an unfinished migration; changes made during the transition are kept
```

The suffix is stored in `server/tld` (under the main folder). During the transition the old one is in `server/tld-old`. Each step's backup is in `backup/domain-<time>-set|finish` (mode 0700). `set` changes nginx, mkcert certificates, the dnsmasq configuration, `/etc/resolver/<suffix>` and the panel origin; a failure midway restores everything. `sudo` is only for dnsmasq and `/etc/resolver`; from the panel the password is sent over stdin.

## dnsmasq files (`macpanel dns`)

```
macpanel dns status               # JSON: locked or not, what is answered, whether it needs an update (read-only)
macpanel dns lock --dry-run       # show what will be answered without changing anything
macpanel dns lock                 # lock, or update when already locked (needs sudo)
macpanel dns lock --tailnet       # also answer Tailscale devices; --local goes back to this Mac only
macpanel dns unlock               # back to the Homebrew service and files (needs sudo)
macpanel dns script install       # print the script that runs with sudo, without running it
```

dnsmasq runs as root. `macpanel dns lock` copies its program from Homebrew to `/Library/MacPanelDNS`, writes its own configuration from the suffix, address and forwarding in use now, then replaces the Homebrew service. On a new Mac it also writes `/etc/resolver/<suffix>`. Local names, and internet names while encrypted DNS is on, go unanswered for a few seconds; if the answers do not come back, everything is restored. If your configuration has an option MacPanel does not know, the line is named and nothing is changed.

Once locked, editing files in the Homebrew folder or running `brew upgrade dnsmasq` does not change what runs: run `macpanel dns lock` again to update the copy. Do that too after this Mac's Tailscale address changes. `macpanel domain` and `macpanel doh` write through the same script and still ask for the password once.

## Workers and cron

A replacement for Supervisor and crontab, run by launchd (runs after you log in on the Mac).

```
macpanel worker add <name> --type php|node|python|cmd --dir <folder> --cmd "<command>" [--php 8.4] [--procs 2] [--env KEY=value]
macpanel worker add <name> --type shell --dir <folder> --script-stdin     # script body is read from stdin
macpanel job add <name> ... <one schedule>
macpanel job add <name> --type url --url https://site.lab/schedule/run --cron @hourly
macpanel worker|job list | status | restart | remove | logs
macpanel worker|job runs <name> [--json]                                 # history: when it ran, how long, and the result
macpanel worker|job disable | enable <name>                              # pause (stays off after the Mac restarts) | turn on again, also after a restore
macpanel worker|job edit <name> [the same options as add]                # only what you name changes; the old version comes back if the new one fails
macpanel worker|job show <name>                                          # what the task has (JSON); of the environment only the names
```

Without `--php`, a new PHP task uses the PHP version of the site that owns its folder. Outside a site's folder it uses the Homebrew default. Existing tasks do not change.

**Task types**

| Type | Content | Restrictions |
|---|---|---|
| `shell` | Multi-line zsh script, stored at `~/MacPanel/server/tasks/<name>.sh` (readable only by you), run in the working folder | Unrestricted (pipes, redirects, variables). Max 20000 bytes. Through the panel it requires re-entering your password and is logged |
| `php`, `node`, `python` | A single command, e.g. `php artisan schedule:run` | The first program must match the type; no quotes, pipes, or `$`; inline code flags (`-r`, `-e`, `-c`) are rejected |
| `url` | Requests an `http(s)` address via curl (120-second limit) | No spaces or quotes |

**Cron job schedule** (choose one): `--every 5m` or `2h` (every N minutes or hours), `--at 03:00` (daily), or `--cron "<5 columns>"`.

`--cron` uses the format `minute hour day-of-month month day-of-week`, with `*`, lists `1,15`, ranges `8-17`, steps `*/10` or `8-17/2`, and short names (`mon-fri`, `jan`). Aliases: `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly`, and `@reboot` (at login). Examples: `*/15 8-17 * * 1-5` (every 15 minutes during working hours), `0 3 1 * *` (the 1st at 03:00).

Two limits are deliberately rejected, not silently translated, because launchd differs from cron:
- Day-of-month **and** day-of-week must not both be restricted (cron uses OR, launchd uses AND).
- Expressions that expand to more than 500 schedule entries are rejected; make the minutes or hours less frequent.

The time zone follows the Mac. The `macpanel job list` output separates schedule and command with a tab.

**Suggestions for Laravel projects**

```
macpanel laravel queue show|retry|forget <site> [id ...]    # failed jobs and latest errors (JSON) | queue again | drop from the list; no id = all
macpanel laravel detect      # JSON: Laravel projects in nginx and scheduler/worker suggestions (read-only)
```

In the **Workers and cron** menu, the **Laravel projects** card uses the output of this command. A project is recognized from an nginx site whose `root` is a `public/` folder under `~/MacPanel/wwwroot` and which has `artisan`. Suggestions are built from the project's contents, not guesses:

| Part | Suggested when | Not needed when |
|---|---|---|
| Scheduler (cron `php artisan schedule:run` every minute) | The code has scheduled tasks (`$schedule->command(...)` in `app/Console/Kernel.php` or `Schedule::command(...)` in `routes/console.php`; commented-out lines are not counted) and no cron job exists yet | There are no scheduled tasks |
| Queue worker (`php artisan queue:work`, or `horizon` if `laravel/horizon` is installed) | `QUEUE_CONNECTION` is not `sync`/`null` **and** some code dispatches jobs (`ShouldQueue`, `dispatch`) | `QUEUE_CONNECTION=sync` (jobs run immediately in the request), or no code dispatches jobs |

If the code dispatches jobs but `.env` has no `QUEUE_CONNECTION`, the status is **Check**. Only the `QUEUE_CONNECTION` value is read from `.env`. The **Create scheduler** / **Create worker** buttons open a dialog showing the name, folder, command, and schedule before creating (using the same `macpanel job add` / `macpanel worker add`); **Create manually** is also available for items that are not suggested. Nothing is created automatically.

## Docker
```
macpanel docker status|overview|stats
macpanel docker container start|stop|restart|remove|logs <name>
macpanel docker image pull|remove <ref> | prune
macpanel docker compose list | up|down|ps|logs <project>
macpanel docker app list                           # app catalog and its status (JSON)
macpanel docker app versions <id>                  # selectable versions
macpanel docker app inspect <id>                   # review image, ports, volumes, .env variable names before installing
macpanel docker app install <id> --ref <version> [--accept-unverified]   # the flag is required for apps from outside sources
macpanel docker app remove <id> [--delete-data --yes]   # data is kept unless --delete-data
macpanel docker app source list|add <url>|sync <id>|remove <id>   # additional catalog sources from a Git repo
macpanel docker location status|move <internal|/Volumes/name>|forget-backup   # Docker data location; the old one is kept as a backup
macpanel service autostart docker on|off|status    # starts by itself at login; does not start or stop it now
```

## Services and apps
```
macpanel service list
macpanel service start|stop|restart|logs <name>   # stop: stays off, also after the Mac restarts; restart does not turn on a stopped service
macpanel app list                                 # optional apps and their status
macpanel app install|remove <name>
macpanel nginx test | reload
```

## Reinstall and restore
```
macpanel setup check [--json]                     # check every piece; exit code 1 when the panel cannot be used
macpanel setup agents | certs | workers           # backup schedule and log rotation | missing certificates | workers saved by uninstall level 2
macpanel setup upgrade                            # apply release changes outside the panel (nginx, schedules); safe to repeat, ./install.sh runs it for you
macpanel setup old-name                           # workers and cron jobs that still use the old name; read-only
macpanel setup plan mariadb|mysql|pgsql|redis|mise [--json]   # before installing: download size, disk space, port, and what is in the way; read-only
macpanel setup db mariadb|mysql|pgsql             # install one database on loopback; existing data is not overwritten, and running it again continues
macpanel setup redis | mise                       # install Redis and run it on loopback | install mise (Node, Go, Python, pnpm versions)
macpanel setup stack [--php 8.4,8.5] [--db ...] [--yes]   # PHP, database, Redis, Composer, runtimes; without --yes only a plan
macpanel restore plan [backup] [--json]           # compare a backup with this Mac (read-only)
macpanel restore packages [backup] [--casks] [--yes]      # install packages from the manifest
macpanel restore db <engine> [backup] [--yes]     # load a dump, only into an engine that is still empty
macpanel restore list | check | show [backup]     # backups on every disk | verify and read the contents | contents and results (JSON)
macpanel restore apply [backup] --sites ... --dbs ... --tasks ... [--key-stdin] [--no-build] [--yes]   # restore the selection; without --yes only a plan
macpanel restore apply [backup] --sites shop --dbs mariadb:shop --replace shop,mariadb:shop --yes      # replace what is here; the current version is kept first
macpanel restore drill [backup] [--every N]       # restore test in a temporary place; --every: days between automatic tests, 0 = off
macpanel restore undo | forget <id>               # swap back with a kept version | delete it (the id is in `macpanel restore list`)
```
Add `--lang en` for English output. The full steps are in the chapter Reinstalling MacPanel.

## Backups and updates
```
macpanel backup run | list | prune | delete | ls | extract
macpanel backup config get|set                    # schedule and retention
macpanel backup extras info|db|restore [--days N] [--dry-run]   # old dumps and extracted files: their size, or delete those older than N days
macpanel backup loc list|set|move|forget           # single backup location (internal or /Volumes/<disk>), move old backups
macpanel backup folders list|add|remove [folder]   # extra folders in every backup, e.g. ~/Documents/work
macpanel repos list|scan|mute|unmute              # git repositories with commits or changes that were not sent (no network)
macpanel backup dest status|set|clear|install-age  # offsite destination (--dir /Volumes/<disk>/...), age public key (--age-recipient age1..., empty = turn off), and installing age
macpanel audit list|scan|auto on|off              # published security holes in the composer, npm and pnpm packages of projects; scan needs internet
macpanel audit mute|unmute <project>              # stop or start reminding about one project
macpanel support list                             # until when the installed versions get security fixes (no network)
macpanel update check [--json]                    # grouped: runtimes, services, apps, tools, libraries, panel
macpanel update plan <target> [--json]            # plan (read-only): requested, dependents upgraded along, pins removed temporarily, services restarted, skipped
macpanel update apply <package> [--allow-pinned] [--allow-major] [--no-backup] [--dry-run]   # target: formula, mise:<tool>, npm:<app>, docker:<id>, lib:all; --allow-major for npm and Docker (data copied), CLI tools, and libraries skipped only for a major version; exit code 3 = partial success
macpanel update auto status|preview [--json]      # automatic updates: state, or how each update is judged right now (read-only)
macpanel update auto on|off|set [--mode install|notify] [--every weekly|daily] [--day sun..sat] [--time HH:MM]   # off by default; on installs the LaunchAgent, off removes it
macpanel update auto ack                          # continue after a failure
macpanel update inventory [--json]                # every installed Homebrew package: type, pin, used by, outdated, removable/lock reason (read-only)
macpanel pkg remove <name> [--cask] [--json]      # plan to remove one CLI tool or Mac app: size, orphaned libraries, Brewfile line (read-only)
macpanel pkg remove <name> [--cask] --yes         # run: checks repeated, brew uninstall without --force/--zap, then the Brewfile line is removed (backup .bak-<time>)
macpanel pkg autoremove [--json]                  # preview unused libraries (brew autoremove --dry-run) with sizes
macpanel pkg autoremove --yes --expect <code>     # run; refused when the list changed or contains a package MacPanel uses
macpanel update panel                             # MacPanel version and the result of the last update; to install: macpanel update apply panel
macpanel update apply newver:mise:<tool>@<series>   # install a new series side by side (node@28, python@3.15); default unchanged
macpanel update apply newver:php:<series>           # new PHP series (e.g. 8.7): the old series is moved to php@X.Y, all FPMs side by side
macpanel update pin <formula> [--off]             # hold a Homebrew formula (e.g. composer) so it does not jump to a new major version
macpanel php rotate [--dry-run]                   # move the old PHP series from the php formula to php@X.Y (side by side)
```
Commands that install, update, or remove packages share one lock, including `macpanel ext` and database version changes. While one of them runs, the others are refused with a message; repeat them once it finishes.

## System
```
macpanel sys folder [folder]                      # what is in one folder: size of each part and when it was last used (JSON)
macpanel sys procs [--all] | disk | volumes | exposure | security | docker | dns | stats | kill | hw | ssd | net [--dns-name name]
```

## Disk space and memory (`macpanel clean`, `macpanel mem`)

Also available in the panel: **System > Disk space** and **System > Memory**. Every `macpanel clean` command that deletes or moves something follows the same rules:

- Without `--apply` it is only a preview. None of them use `sudo`.
- Only **ids** from `scan` are accepted, never paths. The target is checked again right before it is deleted or moved. A symlink only loses the link, never its target.
- Anything that cannot be confirmed as safe is skipped with a reason, for example because its app is running or the process list cannot be read. Folders macOS refuses are reported, not treated as empty.
- Installers, apps, and schedule files are moved to the **Trash**, not deleted permanently. Finder's "Put Back" is not available; restore an item by dragging it out of there.
- In the panel, deleting asks for your password again (some actions also for a confirmation word) and is logged in Activity. An API token cannot trigger deletion.

### Caches
- `macpanel clean scan`: measures the known locations, plus the direct subfolders of `~/Library/Caches` and `~/.cache` that are discovered automatically, then saves the result. Read-only. Sizes that cannot be read are marked "partial", not guessed.
- `macpanel clean last`: shows the most recent analysis result.
- `macpanel clean run <id> [<id> ...] [--apply]`: cleans entries. The Careful level also needs `--confirm-careful`, and caches of the Review class need `--confirm-review`. The Locked class (Apple system caches, apps that are running, not fully readable) is never deleted.
- `macpanel clean whitelist list|add <id>|remove <id>`: the **protection** list. A protected entry is never cleaned, even if named directly in `macpanel clean run`. In the panel: the **Protect** button on every row. If the list file (`~/.config/macminiops/clean-whitelist.json`) is damaged, cleanup stops; fix or delete that file.
- `macpanel clean history [--limit N]`: the last 200 cleanups with the total space freed. Only ids, sizes and skip reasons are stored, never file paths. In the panel: the **Cleanup history** card.

| Level | Contents | Handling |
|---|---|---|
| Safe | automatically regenerated caches (Go, Homebrew, npm, pnpm, pip/uv, Composer, node-gyp, golangci-lint, Chrome, Puppeteer, npm proxy cache), old Homebrew package versions, dangling Docker images and build cache older than 7 days, Trash, old rotated logs | can be selected directly; the contents are deleted, the folder itself stays |
| Careful | one-off folders in `backup/`; all Docker build cache (the next build is slower); Colima image cache (used to rebuild the VM boot disk; Colima does not re-download it by itself) | one at a time; in the panel the folder name must be retyped |
| Shown only | Documents, sites, database data, regular backups, Docker data, Applications | never deleted |

Docker entries can only be measured and cleaned while Docker is running.

### Old installers
`macpanel clean installers scan` and `macpanel clean installers trash <id> [<id> ...] [--apply]`: installers (`.dmg`, `.pkg`, `.mpkg`, `.iso`, `.xip`) in `~/Downloads` and `~/Desktop` (one subfolder level). Hidden files and files modified less than 10 minutes ago are left out. In the panel: the **Old installers** card.

### Applications
`macpanel clean apps scan|last` and `macpanel clean apps remove <id> [<id> ...] [--apply]`: your own apps in `/Applications` and `~/Applications`, at most 10 at a time. In the panel: the **Applications** card.

- **Moved with the app**: its leftovers in `Library/Caches`, `Library/Saved Application State`, `Library/HTTPStorages`, and `Library/WebKit`.
- **Kept** and only reported: `Application Support`, `Preferences`, `Containers`, and a LaunchAgent with the same label.
- **Not selectable**: apps that need admin (for example from the App Store), were installed with Homebrew (remove them in **System > Packages**, so the Homebrew record goes too), are protected (`com.apple.*` and remote access and network apps, for example Tailscale and Cloudflare), are running, or cannot be checked.

### Schedules whose program is gone
`macpanel clean agents scan` and `macpanel clean agents disable|trash <id> [<id> ...] [--apply]`: LaunchAgents in `~/Library/LaunchAgents` whose program no longer exists, so they fail every time they are due. In the panel: the **Scheduled jobs (LaunchAgents)** card.

- `disable` stops the schedule and renames its file to `.plist.disabled`. To enable it again, rename it back and log in again.
- `trash` stops it and then moves its file to the Trash.
- Labels `com.macminiops.*` and `com.apple.*` are protected. A schedule whose program cannot be determined is never touched.

### Project dependencies
`macpanel clean purge scan|last` and `macpanel clean purge run <id> [<id> ...] [--apply]` delete the `node_modules` and `vendor` folders of inactive projects. Both can be installed again from the lockfile (`npm install`, `composer install`). Deletion is **permanent**, but project files and the lockfile are not touched. In the panel: the **Project dependencies** card.

The search starts from the home folder (depth 6, at most 60 seconds). `~/Library`, hidden folders, `~/MacPanel`, symlinks, and other disks are skipped. A folder can only be deleted when all of these hold:

- the project has a lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock(b)`, or `composer.lock`);
- it is **not served by nginx**, including by a disabled site. If the nginx configuration cannot be read, everything counts as served;
- it is **not used by a process**: no process has its working directory inside the project. If the process list cannot be read, everything counts as in use;
- it is **inactive for 30 days**: no change to the project folder, its top-level entries, the lockfile, or `.git`. Changes inside `node_modules` and `vendor` do not count.

### Maintenance
`macpanel clean optimize scan` and `macpanel clean optimize run <id> [<id> ...] [--apply]` run two tasks. In the panel: the **Maintenance** card.

- `op:saved-state`: deletes `*.savedState` folders in `~/Library/Saved Application State` that have not changed for 30 days or more.
- `op:ql-cache`: empties the Quick Look thumbnail cache. The reported size is the real difference before and after, including 0.

Tasks that need `sudo` or cut the network (flushing DNS or routes, Spotlight reindex, font cache) are intentionally absent.

### Large files and external disks
- `macpanel clean large scan` and `macpanel clean large last`: the 50 largest files (200 MB and up) in the home folder, at most 60 seconds. Read-only. Sizes are the space really used on disk. `~/Library`, the Trash, symlinks, and other disks are skipped. If time runs out the result is marked incomplete. In the panel: the **Large files** card. Names that contain a long hash (for example in `.git/objects/pack`) are masked there and have no copy button; find those files in Finder by size.
- `macpanel sys vol scan /Volumes/<name>` and `macpanel sys vol last`: usage of each top-level folder of one mounted external disk, and files of 200 MB and up, at most 180 seconds. Read-only.
- `macpanel sys drive list`: external disks that are plugged in with their volumes, mounted or not, and disk images mounted in `/Volumes` (JSON).
- `macpanel sys drive check <id> [--eject]`: whether the volume (or its whole physical disk) is safe to release: running Docker, running backup, open files (JSON).
- `macpanel sys drive mount <id>`, `macpanel sys drive unmount <id> [--force]`, `macpanel sys drive eject <id> [--force]`: mount, unmount (the disk stays connected), or eject its physical disk. `<id>` is a volume identifier such as `disk5s1`; internal disks are refused. `--dry-run` only prints the commands. `--force` only skips open files, never a running Docker or backup.

### Memory
- `macpanel mem top`: a memory summary, the biggest consumers per service, and saving suggestions. The suggestions only mention running optional services and PHP-FPM versions not used by nginx.
- `macpanel mem swap`: swap used and total, free RAM, memory pressure as macOS reports it, and up to 8 processes holding the most compressed or swap memory with their type. Read-only (JSON).

macOS uses free RAM as a file cache, so a high "used" figure does not necessarily mean a problem. Look at **memory pressure** and swap.

## Tailscale (`macpanel tailscale`, `macpanel uninstall --level 4`)

From outside your home, the panel and SSH are reached through Tailscale, so Tailscale is treated separately from levels 1-3.

- `macpanel tailscale status`: installed or not, system daemon, and Tailscale status. Read-only.
- `macpanel tailscale devices`: devices on your Tailscale (name, OS, Tailscale IPs, online) as JSON. Read-only; the panel uses it to name session IPs and for the list of devices allowed to open the panel.
- `macpanel tailscale install`: an installation plan (Homebrew package + a system daemon that runs from boot). Add `--apply` to execute. `sudo` steps are called per step with fixed commands. Logging in to Tailscale (`tailscale up`) opens a browser and **you must do it yourself**; it is never run automatically.
- `macpanel tailscale start|stop|restart --apply`: starts, stops, or restarts the daemon (a system service, needs sudo). `macpanel tailscale down --apply`: leaves Tailscale without stopping the daemon. Without `--apply` it is only a plan. `stop` and `down` cut off remote access, so they refuse to run from an SSH session that comes through Tailscale unless `--allow-remote-cut` is given.
- When Tailscale is installed as an app (Tailscale.app), the commands that change it are refused: sign-in, the connection, and starting automatically are set in that app.
- `macpanel uninstall --level 4`: removes **only** Tailscale (stop the daemon, delete the package). The panel, sites, databases, backups, and `/etc/resolver` are unchanged. Without `--apply` it is only a plan.

Level 4 safeguards: remote access ends afterwards, so the command refuses to run from an SSH session that came in through Tailscale (the session would drop midway) unless `--allow-remote-cut` is given, and asks you to retype the machine name. The device stays listed in the Tailscale admin console until you delete it there. The app version (not Homebrew) is removed through Finder.
