# API and AI agents

Almost everything you can do in the panel is also available through the API, so scripts or AI agents can control the panel. What is deliberately closed is listed below. There are three routes: the `panelctl` command, MCP for AI agents, and direct HTTP.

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
| `read` | Read only (GET). A site's app and PHP logs (`kind=app`, `kind=php`), the logs of workers, cron jobs and containers, the Laravel queue, and the slow queries of a database need `full`, because they can hold visitor data |
| `operate` | Read, plus actions that do not require re-verification: add sites and databases, change site settings, resume a site, make a dump, install a PHP or runtime version, start a service or container, restart a worker |
| `full` | Everything above, plus actions that require re-verification: deploy, delete, pause a site, stop or restart a service, change config, install apps, run backups, install updates. Deletions must include `confirm` containing the target name |

Read-only accounts always get the `read` level. **Never available through a token**, whatever its level:
- login, 2FA, password, profile, sessions, trusted devices, and token management (`/api/auth`, `/api/me`);
- sign-in history and the devices allowed to open the panel (`/api/security`), and managing panel accounts (`/api/accounts`);
- database credentials (`creds`), database root passwords (`/api/dbroot`), and a site's `.env` contents;
- phone notifications (`/api/notify`);
- outgoing connections of a test copy (`/api/sites/{name}/preview/net`);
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
panelctl mcp                # MCP server for AI agents (see below)
```
Output is always JSON; the exit code is 0 on success, 1 if rejected or failed, and 2 on wrong usage. Configuration:
- `PANEL_URL` (default: this Mac's domain suffix, e.g. `https://panel.lab`; on another computer, set it yourself if the suffix is not `.lab`)
- `PANEL_TOKEN`, or store the token in `~/.config/macpanel/token` with permissions 0600 (looser permissions are rejected)
- `PANEL_CA`: the local CA file, if the device does not yet trust it (mkcert is detected automatically)

From another computer, these commands work only if that device is on the same private network and can resolve `panel.lab`.

## AI agents through MCP
Agents that know MCP (Model Context Protocol), such as Claude Code and Hermes, can use the panel through `panelctl mcp`. The agent gets a fixed list of tools, not free access to the API. No port is opened: the agent starts the command itself, and the command uses the API with your token.

1. Create a token of level `read` in **Settings > API tokens**.
2. Save the token on this Mac. Run the following in Terminal, paste the token, then press Enter. The token is not shown and does not end up in the Terminal history:
```
mkdir -p ~/.config/macpanel
read -rs T; (umask 077; echo "$T" > ~/.config/macpanel/token); chmod 600 ~/.config/macpanel/token; unset T
```
3. Connect the agent:
```
claude mcp add --scope user macpanel -- /opt/homebrew/bin/panelctl mcp
hermes mcp add macpanel -- /opt/homebrew/bin/panelctl mcp
```
For other agents, fill in their MCP configuration:
```
{"mcpServers": {"macpanel": {"command": "/opt/homebrew/bin/panelctl", "args": ["mcp"]}}}
```
Do not write the token in the agent's configuration. After replacing the token, reconnect the agent. Do the same when the panel could not be reached while the agent started, because then only the tools of level `read` are shown.

| Token level | Tools the agent sees |
|---|---|
| `read` | `whoami`, `get_system`, `list_alerts`, `list_sites`, `get_site`, `get_site_logs`, `get_site_deploys`, `list_databases`, `list_services`, `list_tasks`, `list_backups`, `list_updates`, `get_waf_status`, `get_job` |
| `operate` | Everything above, plus `add_site`, `resume_site`, `create_database`, `dump_database`, `start_service` |
| `full` | Everything above, plus `pause_site`, `deploy_site`, `stop_service`, `run_backup`, `get_task_runs`. `get_site_logs` also reads app and PHP logs |

- Pausing a site, deploying, and stopping or restarting a service must include `confirm` with the same name.
- **On purpose there is no tool for**: deleting, restoring, installing updates, changing the firewall, access or the WAF, opening a site to the public, and reading `.env` or credentials. The password of a new database is not given to the agent; see it under **Databases**, the **Access** button.
- Deploys and backups run in the background. The agent follows them with `get_job`.

### How much to trust an agent
Start with `read`, and go higher only when you need it.
- **What limits an agent is the level of the token, not the list of tools.** An agent that may run commands on this Mac can also read the token file and use `panelctl` for everything that token allows. With a `full` token that includes deleting sites and databases.
- Log lines are written by visitors and can hold sentences that try to give the agent orders. The tools mark them as data, but an agent can still be fooled. So let the agent ask before it uses `pause_site`, `stop_service` and `deploy_site`.
- Every change is logged in Activity with the token name. Give each agent its own token, so that you can see who did what and revoke them one by one.

### From another computer
An agent on another computer can run `panelctl mcp` on this Mac over SSH. The token stays on this Mac, and nothing has to be installed on that computer:
```
claude mcp add --scope user macpanel -- ssh mac /opt/homebrew/bin/panelctl mcp
```
`mac` is the name of this Mac in `~/.ssh/config` on that computer. SSH has to sign in with a key, without asking anything; try `ssh mac /opt/homebrew/bin/panelctl whoami` first. Write the full path, because over SSH Homebrew commands are not found by their short name.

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
