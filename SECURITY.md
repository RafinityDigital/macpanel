# Security

MacPanel can run privileged-looking actions on your Mac (restart services, edit nginx config, install packages). Treat it like an admin tool.

## Design (see docs/DESIGN.md)
- Binds to `127.0.0.1` only; expose it through nginx restricted to a private network (Tailscale/VPN). Never port-forward it.
- Login = password + TOTP (Google Authenticator compatible; can be turned off per account). An optional list limits which tailnet devices can open the panel. Destructive actions need the password again (step-up, valid 15 minutes; TOTP is login-only) and retyping the target name.
- No web terminal and no file manager. The panel calls a fixed set of `lab` subcommands with validated arguments (list args, no shell strings). The exception is the Shell task type in Workers and cron: it runs a script the admin writes, as that macOS account, after a password check.
- Hash-chained audit log. TOTP key is stored in the macOS Keychain, not on disk.
- Roles: `admin` and read-only `viewer`. Accounts are created from the local terminal (`panel user add`) or by an admin in the panel (temporary password, shown to nobody afterwards, forced change at first login). 2FA is per account.
- Responses carry a strict CSP (`default-src 'self'`, no inline script, `img-src 'self' data:`); uploaded logos and avatars are raster images only (SVG is rejected because it can carry script).
- Optional per-site public access (Cloudflare Quick Tunnel, `lab public`): each site gets its own loopback listener (a copy of its HTTPS block without the tailnet restriction, because tunnel traffic arrives from this machine), so a forged `Host` cannot reach another site. It always has a time limit, is confirmed explicitly in the panel (with step-up), refuses system sites and proxies to internal services, always blocks dotfiles, is logged in Activity, and never restarts after a reboot. Anyone who knows the random address can reach the site: use test data.
- Optional Apache listens on `127.0.0.1:8080` only, behind nginx; its generated config denies everything by default.

## What runs as root
The panel and `lab` run as a normal user. Root is used in two ways:

- **One-time `sudo` steps.** Changing the local domain, turning on encrypted DNS, installing or removing WARP, installing the firewall helper, and setting up or removing All apps mode ask for the Mac login password. It goes through stdin to one fixed command, is not stored, and is masked in output. These features share one limit: 5 wrong passwords within 10 minutes.
- **Small root services the owner installs.** The firewall helper (`com.macminiops.fw-helper`) accepts three operations over a Unix socket, only from the account that installed it, and cannot block SSH. `com.macminiops.pf-block` loads the block rules. All apps mode (`com.macminiops.tun`, in `/Library/MacPanelTun`) accepts a short request with an action, a port and VPN server IPs, and runs a root-owned copy of `mihomo` pinned by SHA-256.

Other programs running in the same account can send requests to the firewall helper and to All apps mode too. They protect against mistakes, not against malware already running as you.

## Known limits
- Anyone who already controls the macOS account running the panel can alter its database and audit log.
- Installing packages, deploying, and restoring sites run project or third-party code as that account.
- Early project: expect rough edges. Review `docs/DESIGN.md` before exposing it to a network you do not fully trust.

## Supported versions
Only the latest release receives fixes.

## Git history note
Early commits contain a private Tailscale (CGNAT, `100.x`) address of the author's own machine. It is not routable from the internet and grants nothing. History was deliberately not rewritten to avoid breaking clones. Later commits use documentation addresses (`100.64.0.x`), enforced by `scripts/check-secrets.sh`.

## Reporting
Open a private security advisory on GitHub (Security tab) rather than a public issue.

## API tokens (agents and automation)
- `Authorization: Bearer mpt_...`, three scopes: `read` (GET only), `operate` (writes without re-verification), `full` (also step-up actions; deletions still require the typed target name). Viewer accounts are capped at `read`.
- Only the SHA-256 of a token is stored; shown once at creation; 1-365 days; max 10 per account; revocable; last use (time, IP) recorded; every write is audited as `api_call` with the token name. Failed attempts per IP are rate-limited.
- Never reachable with a token: `/api/auth/*`, `/api/me/*` (password, 2FA, sessions, devices, tokens), `/api/security/*`, `/api/accounts*`, `/api/dbroot/*`, `/api/notify*`, `*/creds`, `*/env`. Changing database users, alert thresholds and exposure marks, disk cleanup, and restoring a backup are closed as well. The generated list is `TOKEN_BLOCKED` in `ui/src/api.gen.ts`. Creating a token needs the password (step-up) from a human session.
- 2FA can be switched off per account (password + current code; revokes other sessions and trusted devices). Treat that as a deliberate reduction in security.
