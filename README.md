# MacPanel

**A self-hosted web control panel for macOS: the aaPanel / cPanel experience for a Mac mini or MacBook dev server.**

Manage websites (nginx), multiple PHP versions and extensions, MariaDB/MySQL/PostgreSQL databases, Node/Go/Python runtimes, workers and cron (launchd), deploys, backups and monitoring from one browser UI, protected by password + TOTP and meant to be reachable only over a private network (e.g. Tailscale).

> Status: 0.1, used daily on one Mac mini (macOS, Apple Silicon). macOS only. See "Install" and "Known gaps", and [CHANGELOG.md](CHANGELOG.md).

Keywords: macOS server panel, Mac mini home server, nginx panel for Mac, aaPanel alternative for macOS, cPanel alternative macOS, Homebrew PHP-FPM manager, launchd GUI, self-hosted dev server panel.

## Screenshots

Captured from a throwaway demo instance (fake sites; hostname, IP and account name replaced; no real data). Four different styles and both themes are shown.

| | |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![Websites](docs/screenshots/websites.png) |
| ![Apps](docs/screenshots/apps.png) | ![PHP and runtimes](docs/screenshots/php.png) |
| ![Monitor](docs/screenshots/monitoring.png) | ![Backups](docs/screenshots/backups.png) |
| ![Settings and styles](docs/screenshots/settings.png) | ![Global search](docs/screenshots/search.png) |

## Features
- **Websites:** add/remove/pause sites (PHP, static, reverse proxy), per-site PHP version, rewrite/redirect rules, nginx config editor with version history and automatic rollback on `nginx -t` failure, local HTTPS (mkcert), logs, HTTP health + certificate expiry.
- **PHP:** install 8.2-8.5 side by side, PECL extensions with on/off switches (redis, apcu, xdebug, imagick, igbinary, msgpack, pcov, yaml, memcached, mongodb), FPM pool settings, restart + logs, Composer.
- **Databases:** MariaDB (3306), MySQL (3307) and PostgreSQL create / dump / restore / upload dump (restore refuses dangerous client commands and runs as the project user).
- **Runtimes:** Node, Go, Python, pnpm via mise.
- **Temporary public access (optional):** per-site Public tab opens one site to the internet through a Cloudflare Quick Tunnel (no account or domain), with a confirmation, a time limit and automatic shutdown. See SECURITY.md for the model.
- **Apache (optional):** per-site `.htaccess` support. Apache listens on `127.0.0.1:8080` only, behind nginx, so TLS and the private-network restriction stay in one place.
- **Workers and cron:** supervisor/crontab equivalent on launchd. Task types Shell, PHP, Node, Python and URL; schedules from every N minutes to a full 5-field cron and `@reboot`.
- **Deploy:** per-site git pull, composer, npm/pnpm, artisan, FPM restart.
- **Monitoring:** CPU, memory, disk, load, per-interface bandwidth with 7-day history; alerts for disk, memory, services, site errors, SSL expiry, stale backups.
- **Security:** loopback bind, TOTP at login, password step-up for destructive actions, hash-chained audit log, admin/viewer roles, no web shell.
- **App projects and Docker:** one-click Go, Python, and Next.js projects (launchd worker on loopback + nginx proxy site), optional Docker via Colima with container/image/Compose management and a Compose security policy (no privileged, host network, extra capabilities, devices, or mounts outside wwwroot).
- **Accounts and databases:** panel user management (temporary password, forced change on first login), extra database users per database (read-only / read-write / full, localhost only), root password rotation with verification and rollback.
- **Settings and automation:** panel name and theme, password change, 2FA on/off per account, trusted devices, and scoped API tokens (read / operate / full) with a `panelctl` CLI so scripts and AI agents can drive the panel. Credentials, `.env` contents and login/2FA never go through a token.
- **Housekeeping:** disk and memory cleanup with a three-level catalog (`lab clean`, `lab mem`), staged uninstall (`lab uninstall`), read-only Tailscale status, exposure checker.
- **Interface:** React + Vite. Four visual styles with light/dark and accent colour, global search (Ctrl K), profile menu (avatar or photo, password, 2FA, language), Indonesian and English, skeleton loading, responsive to 320 px, accessible (keyboard, 44px targets, reduced motion). Backend: one Go binary with SQLite.

## How it is built
```
browser -> nginx (TLS, private-network only) -> panel (Go, 127.0.0.1:9100)
                                                   |
                                                   v   fixed subcommands, validated args, no shell
                                                  lab  (cli/: Python wrappers around brew, nginx, launchd, mise, mysql, psql)
```
- `cmd/panel`, `internal/` the Go panel (one package per domain, see `docs/architecture/`). `ui/` the React UI. `cli/` the `lab` command. `nginx/` reference config. `docs/` design, usage, architecture decisions.
- Docs: [docs/DESIGN.md](docs/DESIGN.md) (threat model), [docs/USAGE.md](docs/USAGE.md) (user guide, Indonesian; source in `docs/guide/`, also shown inside the panel), [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md).

## Install
Requirements: macOS (Apple Silicon), [Homebrew](https://brew.sh), and a private network such as [Tailscale](https://tailscale.com).

```sh
git clone https://github.com/RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run     # show the plan, change nothing
./install.sh               # asks for confirmation (use --yes to skip)
```
The repo is private: on a new Mac first run `brew install gh && gh auth login` with an account that has access. After the clone the installer needs no GitHub access.

The installer installs missing Homebrew packages, lays out `~/MacPanel/server`, builds the UI and the Go binaries, creates the Keychain key, certificates and the LaunchAgents (panel on 127.0.0.1:9100, daily backup, log rotation), adds `https://panel.lab` to nginx and starts it. It never uses `sudo` or asks for passwords. It ends with a check of every piece and exits 1 when the panel cannot be used; steps that need you (DNS and certificate trust need `sudo`) are printed as commands. Running it again is safe and does not overwrite your changes.

Options: `--with minimal|recommended` (recommended adds PHP, one database, Redis, Composer and runtimes; `--php`, `--db`), `--no-brew`, `--no-system`, `--tld NAME`.

Reinstalling, or moving to a new Mac with a backup: see the guide chapter "Reinstalling MacPanel" (Backup → Restore from backup in the panel, or `lab restore`).

Tested: `cli/tests/test_install_sh.py` runs the whole script in a sandbox with stand-ins for Homebrew, launchd, the Keychain and nginx: first run, second run, a failure at each step, missing tools, other home folders. The `install` workflow (started by hand: `gh workflow run install`) runs it for real on a clean macOS runner.

## Known gaps
- macOS on Apple Silicon with Homebrew only; no Linux support. The `~/MacPanel/server` layout is fixed (the installer creates it).
- Translation: the whole interface is Indonesian and English. Still Indonesian only: the in-panel user guide, hardware/network/disk-forecast alert texts, the disk-cleanup catalog descriptions, and error messages returned by the server.
- Backups are local; no offsite upload. Local HTTPS uses mkcert; no ACME. Alerts: in panel and optional ntfy push; no email, Telegram or webhook.
- macOS Homebrew PHP compiles bundled extensions statically, so only PECL extensions can be toggled.
- No file manager and no web terminal, by design. Anything needing `sudo` is shown as a command for you to run.
- The installer passed on a freshly provisioned Mac (the `install` workflow, minimal profile, 2026-12-23); the recommended profile has not run there yet. Restoring sites onto another physical Mac has not been tried.
- Not restored: Docker volumes, Tailscale, the 2FA key, DNS and certificate trust. Adminer, Uptime Kuma and the local resolver on port 5354 have no installer.

## Contributing
Issues and PRs welcome. See [CONTRIBUTING.md](CONTRIBUTING.md); `make check` is the gate.

## License
MIT
