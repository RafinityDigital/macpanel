# MacPanel

**A self-hosted web control panel for macOS: the aaPanel / cPanel experience for a Mac mini or MacBook dev server.**

Introduction with a short video: [rafinitydigital.github.io/macpanel](https://rafinitydigital.github.io/macpanel/)

Manage websites (nginx), multiple PHP versions and extensions, MariaDB/MySQL/PostgreSQL databases, Node/Go/Python runtimes, workers and cron (launchd), deploys, backups and monitoring from one browser UI, protected by password + TOTP and meant to be reachable only over a private network (e.g. Tailscale).

> Status: used daily on one Mac mini (Apple Silicon), without an external audit. macOS only. See "Install" and "Known gaps", and [CHANGELOG.md](CHANGELOG.md).

Keywords: macOS server panel, Mac mini home server, nginx panel for Mac, aaPanel alternative for macOS, cPanel alternative macOS, Homebrew PHP-FPM manager, launchd GUI, self-hosted dev server panel.

In Terminal, after [installing](#install):

```sh
macpanel            # version, state, and the problems there are
macpanel open       # open the panel in the browser
macpanel update     # show the new version, ask, install it
macpanel restart    # restart the panel; your sites keep running
macpanel help       # and the rest: macpanel site list, macpanel db create, macpanel backup run, ...
```

`lab`, the old name of the same command, ended in 1.13.0: it only says to use `macpanel`.

## Screenshots

Made-up demo data, in the default style Studio and in three of the other styles.

| | |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Websites](docs/screenshots/websites.png) |
| ![Apps](docs/screenshots/apps.png) | ![Runtimes](docs/screenshots/php.png) |
| ![Monitor](docs/screenshots/monitoring.png) | ![Backups](docs/screenshots/backups.png) |
| ![Settings and styles](docs/screenshots/settings.png) | ![Global search](docs/screenshots/search.png) |

## Features

**Sites and code**
- **Websites:** add sites from a new folder, an existing one, a Git repository or an app on a port; pause, clone and remove them; PHP version per site, rewrite rules, extra domains, basic auth and IP limits, `.env` editor, local HTTPS (mkcert) and logs. The nginx editor keeps versions and rolls back when `nginx -t` fails.
- **Quick install:** Laravel, WordPress, Go, Python and Next.js projects with their site, database or worker.
- **Existing apps:** a Go, Next.js, Node or Python project from a folder or a Git repository is recognized, built and run at its own https address, with its `.env` and a new database.
- **Website analytics:** page views, visitors, sources, countries, browsers, bots, response times, errors, and the slowest and failing pages, for all sites and for each site, from today up to 1 year. Counted from the nginx log on your Mac. No script in your sites, no outside service. You choose how long logs are kept and can delete them.
- **Light WAF:** recognizes scanners and common attacks, blocks by IP address, browser name, page or country on all sites or on chosen ones, and limits how fast a visitor or a sign-in form may be used. Its rules only log until you switch a site to blocking.
- **Error pages and maintenance mode:** when nginx refuses a visitor or an app does not answer, a readable page says so, in Indonesian or English, with a request number that you can look up. Per site you can use HTML of your own, or show visitors a maintenance page while your own devices still open the site.
- **Deploy:** git pull, composer, npm/pnpm, artisan and restart per site, first-time Laravel setup, a deploy key for private repositories, and a GitHub webhook receiver. A failed deploy goes back by itself, and the last five can be undone.
- **Local domain:** `.lab` by default; the suffix can be changed for all sites, with rollback.
- **Public access (optional):** open one site to the internet through Cloudflare, at a temporary random address or at a permanent name on your own domain, such as `shop.example.com`. The domain is set up once for all sites and also gives the GitHub webhook its address. See [SECURITY.md](SECURITY.md).
- **Apache (optional):** `.htaccess` support behind nginx, on loopback only.

**Runtimes and data**
- **PHP:** 8.2 and newer side by side, PECL extensions with on/off switches, FPM pool settings, a default version for the terminal, Composer.
- **Other runtimes:** Node, Go, Python and pnpm via mise.
- **Databases:** MariaDB (3306), MySQL (3307) and PostgreSQL (5432): install, create, dump, restore, extra users with limited privileges, root passwords, and server settings for MariaDB and MySQL. Major version changes are rehearsed on a copy first and roll back on failure. Redis browser and settings.
- **Workers and cron:** a supervisor and crontab replacement on launchd. Task types Shell, PHP, Node, Python and URL; schedules from every N minutes to 5-field cron. Edit and pause them, see when each one ran and what a failed run printed, and get an alert when one fails. For Laravel sites, failed queue jobs can be read and tried again.
- **Docker (optional):** Colima with an app catalog, updates for catalog apps, containers, images and Compose projects. A policy rejects privileged containers, host networking, `docker.sock` and ports outside `127.0.0.1`.

**The Mac itself**
- **First steps:** a "Start here" card and an Installation health page list what is left to set up on this Mac, with the reason and the next step.
- **Monitoring:** CPU, GPU, memory, disk, temperatures, fans, power, bandwidth and connectivity with 7 days of history. Alerts in the panel and, optionally, on your phone through ntfy or Telegram, with a weekly summary.
- **Network:** which services are open to the home network, port blocking, SSH login check, `.lab` DNS check, encrypted DNS, Tailscale status.
- **Proxy:** send traffic through a Trojan/VLESS/VMess/Shadowsocks/Hysteria2 account or subscription, Tor, Cloudflare WARP or your own proxy, for apps that follow the macOS proxy or for all apps. Strict mode holds traffic when the connection dies.
- **Backups:** schedule, retention, an internal or external disk, extra folders of your own, `age`-encrypted secrets, and restore of sites, databases, workers and cron jobs on a new Mac, or of one site on the same Mac. A backup is restored into a temporary place every week to prove that it works, and git commits that were never pushed are listed.
- **Updates:** MacPanel itself with one button, and Homebrew packages, runtimes, npm apps and Docker apps with a plan before anything changes. Automatic updates for safe command-line tools exist and are off by default.
- **Security of your projects:** known holes in composer, npm and pnpm packages with the version that closes them, how long your PHP, Node, database and Laravel versions are supported, and settings that are in `.env.example` but missing from `.env`.
- **Housekeeping:** disk cleanup, what is inside a large folder and when it was last used, memory and swap, external disks, Homebrew package removal, staged uninstall.

**Access and automation**
- **Security:** TOTP, password check for destructive actions, active sessions, sign-in history and alerts, trusted devices, a list of devices allowed to open the panel, hash-chained audit log. Roles: admin, read-only, and your own: pick what a role may do, and the sites and databases per account.
- **Automation:** scoped API tokens (read / operate / full), the `panelctl` CLI for scripts, and an MCP server (`panelctl mcp`) for AI agents such as Claude Code, with a fixed set of tools per token level and none that deletes, restores or shows credentials.
- **Menu bar:** an icon on the Mac itself with the state of the server, your sites, alerts and updates, and notifications when you turn them on. It only reads; it can restart a panel that does not respond. Native macOS menu, no browser needed.
- **Interface:** Indonesian and English. Six styles, each light and dark, with your own accent color: Studio (the default), Konsol, Repo, Mainframe, Terakota and Laut Malam. Global search (Ctrl K), works down to 320 px, usable by keyboard.

## How it is built
```
browser -> nginx (TLS, private-network only) -> panel (Go, 127.0.0.1:9100)
                                                   |
                                                   v   fixed subcommands, validated args, no shell
                                             macpanel  (cli/: Python wrappers around brew, nginx, launchd, mise, databases, docker)
```

| Path | Contents |
|---|---|
| `cmd/`, `internal/` | The Go panel, one package per domain, and the root firewall helper (`cmd/fwhelper`) |
| `ui/` | The React UI (Vite) |
| `cli/` | The `macpanel` (old name `lab`) and `panelctl` commands and the scripts launchd runs |
| `menubar/` | The menu bar app (Swift, AppKit, no libraries) |
| `nginx/` | Reference nginx config and snippets |
| `docs/` | User guide, design, architecture, decisions, OpenAPI spec |

Documents:
- User guide: [English](docs/USAGE.en.md), [Indonesian](docs/USAGE.md). The source is in `docs/guide/`; the panel shows it under Documentation.
- Design and threat model: [English](docs/DESIGN.en.md), [Indonesian](docs/DESIGN.md).
- [Architecture](docs/architecture/README.md) and [decisions](docs/adr/0001-repo-structure.md).
- [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md).

## Install
On a Mac with Apple Silicon, paste this in Terminal:

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"
```

It checks the Mac, offers to install [Homebrew](https://brew.sh) when it is missing, downloads the newest release to `~/MacPanel/server/panel`, and starts `install.sh` there. That shows its plan and asks before it installs anything. The panel comes finished from the release page, so Go, Node and pnpm are not needed. Tested on macOS 26 and 27. Ports 80 and 443 must be free, so quit Laravel Herd, Valet or MAMP first.

To open the panel from your other devices you also need [Tailscale](https://tailscale.com). nginx accepts this Mac and Tailscale addresses only and answers 403 to the rest, your home network included.

To read the script first:

```sh
curl -fsSLo get.sh https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh
less get.sh
bash get.sh
```

Or do its steps yourself. With `--build` the panel is built on your Mac instead of downloaded; missing build tools (Go, Node, pnpm) are then installed with Homebrew.

```sh
git clone -b stable https://github.com/RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run     # show the plan, change nothing
./install.sh               # asks for confirmation (use --yes to skip); add --build to build it here
```

The installer downloads and checks the finished panel (a commit that is not a release is built on your Mac), installs missing Homebrew packages, lays out `~/MacPanel/server`, creates the Keychain key, certificates and the LaunchAgents (panel on 127.0.0.1:9100, daily backup, log rotation, the menu bar icon), adds `https://panel.lab` to nginx and starts it. It never uses `sudo` or asks for passwords. It ends with a check of every piece and exits 1 when the panel cannot be used; steps that need you (DNS and certificate trust need `sudo`) are printed as commands. Running it again is safe and does not overwrite your changes.

Options: `--with minimal|recommended` (recommended adds PHP, one database, Redis, Composer and runtimes; `--php`, `--db`), `--build`, `--no-menubar`, `--no-brew`, `--no-system`, `--tld NAME`. With the one line they go after `--`: `/bin/bash -c "$(curl -fsSL ...)" -- --with recommended`. What is checked before the downloaded panel is used, and what that does not prove, is in [SECURITY.md](SECURITY.md#where-the-panel-comes-from).

To update later, press **Update MacPanel** on the Updates page. If a new version does not start, the old one is put back by itself. From 0.3.1 or older, or by hand:

```sh
cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes
```

Sites, databases, accounts and configuration files you changed stay as they are. The panel restarts at the end.

Reinstalling, or moving to a new Mac with a backup: see the guide chapter "Reinstalling MacPanel" (**Backups > Restore from backup** in the panel, or `macpanel restore`).

Tested: `cli/tests/test_install_sh.py` runs the whole script in a sandbox with stand-ins for Homebrew, launchd, the Keychain and nginx: first run, second run, a failure at each step, missing tools, other home folders. The `install` workflow runs it on a clean macOS runner whenever the installer changes. Both profiles have passed there, and so has making a backup, deleting a site with its database and cron job, and restoring them. `get.sh`, the package and its checks have tests of their own (`test_get_sh.py`, `test_fetch_package.py`), with a server on the same machine.

## Known gaps
- macOS on Apple Silicon with Homebrew only; no Linux support. The `~/MacPanel/server` layout is fixed (the installer creates it).
- The panel is a LaunchAgent, so the panel, sites and databases start when you log in at the Mac's screen, not at boot. With FileVault on, the disk has to be unlocked first: at the screen, or on macOS 26 and later also over SSH from the home network. The steps are in the guide, under "The Mac is unreachable after a restart".
- The menu bar app is signed ad hoc, not notarized by Apple. Its icon is only on the screen of the Mac where MacPanel is installed.
- Job logs are translated when the panel shows them; the original output and the help of `macpanel` and `panelctl` are in Indonesian.
- Backups go to one internal or external disk; there is no cloud upload. Local HTTPS uses mkcert; no ACME. No alerts by email or webhook.
- Homebrew PHP compiles bundled extensions statically, so only PECL extensions can be toggled.
- No file manager and no web terminal, by design. A few features ask for the Mac password for one `sudo` step; anything else that needs `sudo` is shown as a command for you to run.
- Sites served by Apache have no settings form and cannot be opened to the public. Restoring them, and restoring onto another physical Mac, have not been tried.
- Permanent public addresses work only with Cloudflare, with one domain per MacPanel and one name in front of it (`shop.example.com`, not `example.com` itself). Cloudflare decrypts that traffic. This has been tested against stand-ins for Cloudflare, not yet with a real account.
- The GitHub webhook receiver listens on loopback only. GitHub reaches it through the public domain; without one, making it reachable is up to you.
- Some parts have not had a security review yet; [SECURITY.md](SECURITY.md) lists them.
- Not restored: Docker volumes, Tailscale, the 2FA key, DNS and certificate trust. Adminer and the local resolver on port 5354 have no installer; Uptime Kuma can be installed as a Docker app.

## Contributing
Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md); `make check` is the gate.

## License
MIT, see [LICENSE](LICENSE). Included and installed components have their own licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MacPanel is an independent project, not affiliated with or endorsed by Apple, cPanel or aaPanel.
