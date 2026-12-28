# API and AI agents

Almost everything you can do in the panel is also available through the API, so scripts or AI agents can control the panel. What is deliberately closed is listed below. There are two routes: the `panelctl` command and direct HTTP.

## API tokens
Create them in **Settings > API tokens** (requires re-entering your password), or in Terminal on this Mac:
```
alias panel=~/MacPanel/server/panel/panel
panel token create <user> --name <name> --scope read|operate|full [--days 90]
panel token list
panel token revoke <id>
```
A token is shown **once** and only its hash is stored. It is valid for 1 to 365 days (default 90), at most 10 can be active per account, and it can be revoked at any time. Last use (time and IP) is recorded, and every change action is logged in Activity as `api_call` with the token name.

| Level | Allowed |
|---|---|
| `read` | Read only (GET). A site's app and PHP logs (`kind=app`, `kind=php`), the logs of workers, cron jobs and containers, and the Laravel queue need `full`, because they can hold visitor data |
| `operate` | Read, plus actions that do not require re-verification: add sites and databases, change site settings, resume a site, make a dump, install a PHP or runtime version, start a service or container, restart a worker |
| `full` | Everything above, plus actions that require re-verification: deploy, delete, pause a site, stop or restart a service, change config, install apps, run backups, install updates. Deletions must include `confirm` containing the target name |

Read-only accounts always get the `read` level. **Never available through a token**, whatever its level:
- login, 2FA, password, profile, sessions, trusted devices, and token management (`/api/auth`, `/api/me`);
- sign-in history and the devices allowed to open the panel (`/api/security`), and managing panel accounts (`/api/accounts`);
- database credentials (`creds`), database root passwords (`/api/dbroot`), and a site's `.env` contents;
- phone notifications (`/api/notify`);
- looking into folders on the Mac (`/api/sys/folder`, `/api/backups/folders/browse`);
- changing the following (reading is allowed): database users, alert thresholds, services marked as intentionally open, disk cleanup, restoring and testing a backup, git repository reminders, reminders and the schedule of the package check, ejecting or scanning an external disk, the Docker data location, the visit logs of sites (deleting them, and how long they are kept), and history (jobs, alerts, the audit log, and how long they are kept).

Features that need the Mac login password (e.g. the local domain, WARP, encrypted DNS) still require it in the request body. Do not give that password to a script or agent.

Treat a token like a password: do not paste it into chat or a repo, keep it in a secrets manager, and revoke it if it leaks.

## panelctl
```
panelctl whoami                     # who am I, token level
panelctl routes [--filter /api/db]  # list of available endpoints
panelctl sites | dbs | services | backups | alerts | system
panelctl hw [--range 1h|24h|7d]     # temperature, fans, power, memory pressure, SSD, disk-full forecast
panelctl netmon [--range 1h|24h|7d] # Tailscale, internet, DNS
panelctl audit | jobs [--limit N] [--cursor C] [-q text]   # paginated history, newest first
panelctl site-add <name> <folder|port> [--php 8.4]
panelctl site-action <name> enable|disable           # disable: full token
panelctl site-remove <name> --confirm <name>        # full token
panelctl db-create <name> [--engine mariadb|mysql|pgsql] [--env <.env file>]
panelctl db-dump <name> [--engine ...]
panelctl db-drop <name> --confirm <name> [--engine ...]   # full token
panelctl service <id> start|stop|restart             # stop, restart: full token
panelctl backup-run                                  # full token
panelctl settings | set --name "..." --theme dark
panelctl get /api/...       panelctl post /api/... '{"key":"value"}'
panelctl job <id>                    # status of one job
panelctl --wait ...         # wait for the background action to finish
```
Output is always JSON; the exit code is 0 on success, 1 if rejected or failed, and 2 on wrong usage. Configuration:
- `PANEL_URL` (default: this Mac's domain suffix, e.g. `https://panel.lab`; on another computer, set it yourself if the suffix is not `.lab`)
- `PANEL_TOKEN`, or store the token in `~/.config/macpanel/token` with permissions 0600 (looser permissions are rejected)
- `PANEL_CA`: the local CA file, if the device does not yet trust it (mkcert is detected automatically)

From another computer, these commands work only if that device is on the same private network and can resolve `panel.lab`.

## Direct HTTP
Send the header `Authorization: Bearer <token>` to `https://panel.lab/api/...`. No cookie or CSRF token is needed. `GET /api/routes` returns the list of endpoints. Its `min_scope` field names the token level a route needs. When `min_actions` is present, that level covers only the actions listed there (for site logs: the `kind` values); the rest of the route needs `full`. Background actions (install, backup, deploy) respond with `202` and a `job`; track it at `GET /api/jobs/<id>`.

Example:
```
curl --cacert rootCA.pem -H "Authorization: Bearer $PANEL_TOKEN" https://panel.lab/api/sites
```

## Error responses
| Code | Meaning |
|---|---|
| 401 | Token is invalid, expired, or revoked |
| 403 | Token level is insufficient, or the route is simply not available through tokens |
| 429 | Too many attempts from one address; wait a few minutes |
