# Security

MacPanel can run privileged-looking actions on your Mac (restart services, edit nginx config, install packages). Treat it like an admin tool.

## Design (see docs/DESIGN.en.md)
- Binds to `127.0.0.1` only. nginx in front of it accepts this Mac and Tailscale addresses (`nginx/snippets/tailnet_only.conf`) and answers 403 to everything else, the home network included. Another VPN does not work out of the box: nginx needs its range in `~/MacPanel/server/nginx/snippets/tailnet_only.conf`, and your other devices need DNS for `.lab`. Never port-forward the panel.
- Login = password + TOTP (Google Authenticator compatible; can be turned off per account). An optional list limits which tailnet devices can open the panel. Destructive actions need the password again (step-up, valid 15 minutes; TOTP is login-only) and retyping the target name.
- Wrong attempts are counted per 15 minutes: 5 for one account from one IP address, 20 for one account from all addresses, 10 from one IP address. Trusted devices, 2FA codes and signed-in sessions have their own counts. Changing the password clears the lock.
- A session ends after 30 minutes without use, and at most 12 hours after sign-in. An admin can set the first limit from 15 minutes to 12 hours.
- No web terminal and no file manager. The panel calls a fixed set of `macpanel` subcommands with validated arguments (list args, no shell strings). The exception is the Shell task type in Workers and cron: it runs a script the admin writes, as that macOS account, after a password check.
- Hash-chained audit log. TOTP key is stored in the macOS Keychain, not on disk.
- Roles: `admin`, `operator` and read-only `viewer`. An operator reaches only the sites and databases an admin picked; a route is closed to operators until it is on the list in `internal/core/operator.go`, and they cannot have API tokens. The limit is about the panel, not about the Mac: a deploy runs project code as your macOS account, so give this role only to people you trust. Accounts are created from the local terminal (`panel user add`) or by an admin in the panel (temporary password, shown to nobody afterwards, forced change at first login). 2FA is per account.
- Responses carry a strict CSP (`default-src 'self'`, no inline script, `img-src 'self' data:`); uploaded logos and avatars are raster images only (SVG is rejected because it can carry script).
- Optional per-site public access (Cloudflare Quick Tunnel, `macpanel public`): each site gets its own loopback listener (a copy of its HTTPS block without the tailnet restriction, because tunnel traffic arrives from this machine), so a forged `Host` cannot reach another site. It is confirmed explicitly in the panel (with step-up, also for every change of the time limit), refuses system sites and proxies to internal services, always blocks dotfiles, and is logged in Activity. By default it has a time limit and does not come back after a reboot. An admin can choose no time limit: the site then stays open until it is turned off and comes back after a reboot under a new address, which the panel sends to ntfy or Telegram when those are on. Anyone who knows the random address can reach the site: use test data, or an app with its own login.
- Optional permanent addresses on your own domain (`macpanel public fixed`, `macpanel public hook`, `macpanel public domain`): the same listener per site, behind one Cloudflare Tunnel for all of them. That tunnel knows the names of open sites and one path of the webhook receiver (`/hook/<site>`); any other name or path gets 404, and the panel, port 443 and the databases are never behind it. An existing DNS record is never changed, and only a CNAME to a tunnel that MacPanel made is ever deleted. Setting the domain, signing in, opening and disconnecting are for admins in the browser, with step-up; API tokens cannot do it. The certificate and the secret of the tunnel are in `~/.config/macminiops/public/domain` (0700, files 0600), not in a backup, and never in a log or a message; the certificate can add DNS records to the domain you picked, so use a domain that does not carry your product. Visitors over http are sent to https before the site or its password is reached; an admin can turn that off per site with step-up, and so can an API token with the level `full`. Cloudflare decrypts the traffic of public addresses.
- Isolation (`macpanel isolate`): a site that is opened to the internet runs in a macOS sandbox (`sandbox-exec`) with its PHP, app, workers, cron jobs and deploys, unless the admin turns that off. If the site is broken into, the code of the attacker can read and write the folder of that site, use the database, Redis and Mailpit that the site used when it was isolated, and reach the internet. It cannot read the rest of the home folder, other sites, the panel or the backups. The admin can allow a folder or a port; SSH keys, the Keychain, the settings and secrets of MacPanel and the backups can never be allowed. What to know:
  - **Nobody has deliberately tried to break out of it yet**, and Apple calls `sandbox-exec` deprecated. Each time something of the site starts, MacPanel first tries with bait files and ports whether macOS enforces the rules, and starts nothing when it does not. That shows that the rules work, not that there is no way around them. Treat it as an extra layer, not as a reason to run code that you do not trust.
  - It does not protect what belongs to the site: its code, `.env`, database, and the keys in them. A site that uses a database administrator account can open every database on that server, and one that uses Redis can read everything in Redis. The check before a site is opened warns about the first.
  - macOS can limit ports here, not addresses. While the internet is open, the site can also reach the home network and the tailnet.
  - nginx runs outside the box. For isolated sites and test copies it follows no link in the project folder; a link to another folder of the same project is served by a fixed path.
  - Installing packages and building run in a wider box: they can write to the caches of the package managers, which other projects use too, and read the settings of those package managers, which may hold a token.
  - During the 7-day trial, which the panel only offers for sites that are already open, reading and connecting on this Mac is written down and not refused. Writing, and everything that can never be allowed, is refused from the start.
  - Isolating the first site that uses PostgreSQL changes `trust` to `scram-sha-256` in the `host replication` lines of `pg_hba.conf`, because Homebrew's default lets any local program copy the whole server without a password.
  - Apache sites, sites on external disks and apps that MacPanel does not start cannot be isolated.
- Test copies (`macpanel preview`) run one Git branch of a site with a folder and database of their own. The process of a copy runs in a macOS sandbox: it cannot open connections to the outside, read other sites, or write outside its folder. Keys of outside services in its `.env` are emptied. An admin can allow outgoing connections for 1 hour, 8 hours or until turned off, in the browser with step-up; API tokens cannot. Meanwhile keys stored in the database or the code work again. What to know:
  - A push only updates copies that already exist. A new branch, a pull request or a fork never creates one, and a push is ignored when it names another repository than the one the copy came from. It needs the webhook secret of the site, like a deploy.
  - Installing packages and building run code of the branch too, and need the internet. That code cannot read your home folder, the other sites or the passwords that MacPanel keeps, and can write only to its own folder and the package caches. It can still read the caches and settings of the package managers, which may hold a token for private packages, so only try branches from people you trust.
  - A copy can hold real customer data. A public address for it asks for a separate confirmation that names the site, also when only uploaded files came along.
  - The panel refuses to change the settings, the nginx config, the PHP version, the rewrites and the webhook of a copy, and to clone it, because that would put it back on the shared PHP. When the record of copies cannot be read, these actions are refused for every site.
  - An operator manages the copies of their own sites only. Limits, outgoing connections and public addresses stay with the admin.
- The WAF (`macpanel waf`) is a set of nginx rules that look at the address of a page and the name of the browser, never at what is sent in a form. It logs by default and blocks per site when you choose so. It stops scanners and careless attacks; it does not make an unsafe app safe. The panel itself is not covered, so that a rule cannot lock you out.
- Visits are counted from the nginx access log on the Mac itself. What follows a question mark in an address is left out of the statistics, because it can hold tokens. The logs of nginx keep it, but the value of a field that is named like a secret (`token`, `password`, `key`, `code` and the like) and a one-time key in the path are written as `***`; a secret with an unusual name can be missed. The error log of nginx cannot be changed this way and can hold a full address. The log of the visits is cut to 7 days by default. The country of a visitor is believed only on the listener of public access, where Cloudflare sets it and replaces what the visitor claims.
- The keys of phone alerts (the ntfy topic and the token of the Telegram bot), webhook secrets and TOTP keys are stored encrypted, with a key from the macOS Keychain. Alerts name sites, disks and services, and Telegram and ntfy can read them. The weekly summary, off by default, also names projects.
- Once a week, `macpanel audit` sends the names and versions of the packages in your projects' lock files to Packagist and the npm registry. It works on a copy of the lock file in an empty temporary folder, with plugins and scripts off, without your tokens, and never contacts a registry address that a project sets. Private packages are left out for composer and npm; in a pnpm lock file they cannot be told apart, so their names are sent too. It can be turned off on the Updates page.
- The comparison of `.env` with `.env.example` returns names of settings, never values.
- The menu bar app and `macpanel status` read a Unix socket of the panel, `~/.config/macminiops/menubar.sock`. Its folder is 0700 and the socket 0600, and the panel asks macOS for the account behind every connection (`LOCAL_PEERCRED`) and closes those of another one before it reads anything. There is one path, it only reads, and its only parameter is the language. No token, password or Keychain item is involved. The answer holds the alerts with their texts, site names and their state, memory and disk in percent, the time of the last backup, and version numbers. It never holds the ntfy topic, tokens or the contents of `.env`. The texts go through the same masking as the output of commands, and the path of your home folder is written as `~`. Any program that runs as you can read it, like it can read your files.
- The menu bar app opens only `https://<site>.<suffix>`, pages of `https://panel.<suffix>` and one fixed page of this guide on GitHub. It puts these addresses together itself, and a link from the socket that does not look like a page of the panel is not opened. It has no button that starts or stops a service or a site. It can restart the panel, only while the panel does not respond.
- Optional Apache listens on `127.0.0.1:8080` only, behind nginx; its generated config denies everything by default.

## What runs as root
The panel and `macpanel` run as a normal user. Root is used in two ways:

- **One-time `sudo` steps.** Changing the local domain, turning on encrypted DNS, locking the dnsmasq files or going back, installing or removing WARP, installing the firewall helper, and setting up or removing All apps mode ask for the Mac login password. It goes through stdin to one fixed command, is not stored, and is masked in output. These features share one limit: 5 wrong passwords within 10 minutes.
- **Small root services the owner installs.** The firewall helper (`com.macminiops.fw-helper`) accepts four operations over a Unix socket: read the status, set one port, confirm a change, and uninstall, which opens every blocked port again. It answers only the account that installed it and cannot block SSH. `com.macminiops.pf-block` loads the block rules. All apps mode (`com.macminiops.tun`, in `/Library/MacPanelTun`) accepts a short request with an action, a port and VPN server IPs, and runs a root-owned copy of `mihomo` pinned by SHA-256. `dnsmasq` (`com.macminiops.dnsmasq`, in `/Library/MacPanelDNS`) answers `.lab` names from root-owned files once you lock it under **System > DNS** or with `macpanel dns lock`. It accepts nothing from a normal account: a root-owned script writes its configuration after the Mac password, from at most two suffixes, two addresses and two upstream servers that must match a fixed pattern.

Other programs running in the same account can send requests to the firewall helper and to All apps mode too. They protect against mistakes, not against malware already running as you.

`tailscaled` from Homebrew also runs as root, through `sudo brew services`, and so does `dnsmasq` as long as you have not locked it. Your account owns the Homebrew folder and the dnsmasq configuration in it, so any program running as you can change what root starts next time, for example after a reboot. Do not treat them as a boundary against malware.

Locking dnsmasq copies the program that is in the Homebrew folder at that moment, and so does every update you approve with your password. The copy is refused when it loads libraries from outside macOS, but its content is not compared with a known checksum: lock it on a Mac you trust.

## Where the panel comes from
`get.sh` clones the branch `stable` from GitHub. The programs and the web interface are not in git. For a release they come from its page on GitHub as `macpanel-<version>-darwin-arm64.tar.gz`; any other commit, or `./install.sh --build`, is built on your Mac. The installer and **Update MacPanel** use the same script for the download, `scripts/fetch-package.sh`. It only takes the package of exactly the release that the code is at, and before anything is replaced it checks:

- the SHA-256 in `SHA256SUMS` on the same release page;
- that the archive holds only the names MacPanel knows, with no links or special files, and is not larger than expected;
- that the package names the same commit as the code on your Mac;
- that the panel in it starts and names that version and commit;
- that the menu bar app in it, when there is one, names that version, is made for Apple Silicon, and has an intact signature. That signature is ad hoc: it shows that the app is whole, not who made it.

A package that fails a check is not used, and the installer or the update stops there. It is not built on your Mac instead, because that would hide the problem.

What this does not prove: the checksum and the package come from the same place, so somebody who can change a release on GitHub can change both. Releases and git tags are not signed. macOS sees programs without a certificate from Apple (they are signed ad hoc, not notarized); they are downloaded with `curl`, which does not mark them for Gatekeeper.

Packages are made by the workflow `.github/workflows/install.yml`, which also records on GitHub which commit and which run they come from. With the [GitHub CLI](https://cli.github.com) you can check that record yourself; MacPanel does not do it for you:

```sh
gh release download v1.9.0 -R RafinityDigital/macpanel -p 'macpanel-*.tar.gz'
gh attestation verify macpanel-v1.9.0-darwin-arm64.tar.gz -R RafinityDigital/macpanel
```

Each package has the licenses of everything in it in `THIRD-PARTY.txt`.

## What has been reviewed, and what has not
There has been no external audit. An internal review covered sign-in, sessions, lockouts, API tokens, password re-verification, how the panel calls `macpanel`, the nginx and Docker Compose policies, webhooks, public access and the root services.

These parts have not had a security review yet:
- access to files: the `.env` editor, logs, and extracting files from a backup;
- downloading a proxy subscription from a URL;
- how the web interface renders text that comes from outside;
- how secrets are stored on disk;
- the database queries.

## Known limits
- Anyone who already controls the macOS account running the panel can alter its database and audit log.
- Installing packages, deploying, restoring sites, and opening the **Queue** tab of a Laravel site run project or third-party code as that account. For an isolated site this happens in its box, except while restoring.
- **Update MacPanel** downloads the branch your copy follows (`stable` after a normal install) and the finished panel of that release from GitHub over HTTPS. When there is no package yet or the download fails, it builds the panel on your Mac if Go, Node and pnpm are there. Only commits that passed the tests reach `stable`, but releases are not signed. See "Where the panel comes from".
- Review `docs/DESIGN.en.md` before exposing it to a network you do not fully trust.

## Supported versions
Only the latest release receives fixes.

## Git history note
Early commits contain private Tailscale addresses (`100.x`), the author's macOS home folder name, and a compiled binary. Addresses in that range cannot be reached from the internet. None of it is a credential: CI scans the whole history with gitleaks. History was deliberately not rewritten, so existing clones keep working. `scripts/check-secrets.sh` keeps such values out of new commits.

## Reporting
Use [Report a vulnerability](https://github.com/RafinityDigital/macpanel/security/advisories/new) (Security tab) rather than a public issue. Only the maintainers can read it.

## What it contacts by itself
There is no telemetry. Once a minute the panel sends one small HTTPS request (`HEAD /`) to `1.1.1.1` and `8.8.8.8` to measure connectivity, and looks up `example.com` to check DNS. Twice a day it asks GitHub, with `git fetch`, whether there is a new version of MacPanel. The finished panel is downloaded from GitHub only when you install or update. When automatic blocking is about to block somebody, or when you press **Check now**, it asks Cloudflare (`https://1.1.1.1/cdn-cgi/trace`, or `www.cloudflare.com`) which IPv4 address this Mac has, so that your own home is not blocked. It remembers the answer for 10 minutes and the question carries nothing else. While the panel's proxy carries all apps, this one question goes around it, straight over the home connection and only to `1.1.1.1`; in strict mode, or behind another VPN, nobody is asked. WAF > Block list has a switch for it. Once a week it sends the names and versions of the packages in your projects to Packagist and the npm registry (see Design; it can be turned off on the Updates page). When you open Updates, Homebrew, npm, mise (for Node, Go, Python and pnpm) and GitHub (for MacPanel itself) are asked for new versions. Features you turn on, such as automatic updates, phone alerts, the proxy, WARP and public access, contact their own services.

## API tokens (agents and automation)
- `Authorization: Bearer mpt_...`, three scopes: `read` (GET only), `operate` (writes without re-verification), `full` (also step-up actions; deletions still require the typed target name). Viewer accounts are capped at `read`.
- Only the SHA-256 of a token is stored; shown once at creation; 1-365 days; max 10 per account; revocable; last use (time, IP) recorded; every write is audited as `api_call` with the token name. Failed attempts per IP are rate-limited.
- Never reachable with a token: `/api/auth/*`, `/api/me/*` (password, 2FA, sessions, devices, tokens), `/api/security/*`, `/api/accounts*`, `/api/dbroot/*`, `/api/notify*`, `/api/menubar*`, `/api/sys/folder`, `/api/backups/folders/browse`, `*/preview/net`, `*/creds`, `*/env`. Changing database users, alert thresholds and exposure marks, disk cleanup, restoring or testing a backup, git repository reminders, reminders and the schedule of the package check, external disks, the Docker data location, the visit logs of sites (deleting them, and how long they are kept), and history (jobs, alerts, audit, retention) are closed as well. The generated list is `TOKEN_BLOCKED` in `ui/src/api.gen.ts`. Creating a token needs the password (step-up) from a human session.
- 2FA can be switched off per account (password + current code; revokes other sessions and trusted devices). Treat that as a deliberate reduction in security.
