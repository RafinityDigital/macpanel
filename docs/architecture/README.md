# Code architecture

This is the map for anyone who wants to add or change a feature. The decision behind this structure is [ADR 0001](../adr/0001-repo-structure.md).

## Layers and dependency rules

```
cmd/panel            entry point: serve, user, token, settings, init-key, inspect     (layer 6)
cmd/genapi           generates OpenAPI, UI path types, error texts, phone messages    (layer 6)
cmd/fwhelper         the firewall root helper, a separate process from the panel      (layer 6)
internal/testenv     test utilities (a test app and a fake CLI)                       (layer 6)
internal/server      composition root: route table, NewApp, Handler                   (layer 5)
internal/overview    aggregator: alerts from several domains                          (layer 4)
internal/menubar     aggregator: the read-only socket of the menu bar app             (layer 4)
internal/<domain>    handlers and logic of one domain                                 (layer 3)
internal/core        App, middleware, sessions, the CLI runner, shared validators       (layer 2)
internal/store       the ONLY place with SQL (SQLite): schema, migrations, queries    (layer 1)
internal/crypto      password hashes, TOTP, encryption, random tokens                 (layer 0)
internal/inspect     `panel inspect`: looks at what visitors send, a separate process (layer 0)
internal/qr          QR codes for the 2FA key                                         (layer 0)
internal/version     the version number that is built in                              (layer 0)
```

`internal/archtest` guards rules 1 to 3 (`make check` fails when one is broken); rule 4 is checked in review:

1. A lower layer does not import a higher one.
2. **Domain packages do not import each other.** Code that two domains use moves to `core`.
3. SQL (`database/sql`, the SQLite driver) lives only in `internal/store`.
4. Every command to the machine goes through `core.App.RunLab` / `RunLabTimeout` / `Mutate` (arguments as a list, no shell). There is no `exec.Command` in a domain, except in the metrics collector (`internal/system/metrics.go`), which only reads. `sudo` steps go through `core.App.RunSudo`.

## Packages

| Package | Contents |
|---|---|
| `core` | `App` (the dependency container), `Route` + `Level` (Public/Pwd/Full/Any), the `Wrap` middleware (session, CSRF, API token, step-up, viewer, rights of a role), `RunLab`, `Record` (audit + job), `StartAsync` (background actions), shared validators (site name, forbidden ports, PHP version), `Local[T]` (state that belongs to a domain) |
| `store` | `Store` and all queries: users, sessions, sign-in attempts, the chained audit log, jobs, API tokens, trusted devices, 2FA, settings, webhooks, versions of the nginx config, metrics, retention |
| `crypto` | Argon2id, TOTP, recovery codes, `Seal`/`Open` (AES-GCM) |
| `qr` | the only place that makes QR codes: matrix rows for the UI, half blocks for the terminal |
| `version` | version, commit, and build time; filled in by `scripts/version.sh` through `-ldflags` |
| `auth` | sign-in, TOTP, sign-out, step-up, `/me`, profile, language, sessions, sign-in history and alerts, trusted devices, 2FA, API tokens |
| `accounts` | managing the accounts of the panel (admins) |
| `settings` | the name and the theme of the panel |
| `setup` | the state of the installation (the "Start here" card, the Installation health page), the plan before an install, installing Redis and mise (database engines: `databases/install.go`) |
| `sites` | nginx sites: list, add and remove, config and templates, the parser of the nginx policy, basic auth and IP rules, extra domains, `.env`, logs and traffic, temporary public access, quick install and cloning, the uptime history |
| `domain` | the local domain suffix: check, change, finish, undo |
| `deploy` | the deploy steps of a site, deploy keys, the Laravel setup, and the receiver of GitHub webhooks (a separate listener) |
| `databases` | MariaDB/MySQL/PostgreSQL: create, drop, dump, restore, upload, settings, users and privileges, root passwords, switching the engine version |
| `redis` | the Redis key browser |
| `backup` | backup schedule and location, list, extract, cleanup, restore from a backup |
| `phpruntime` | PHP versions and the CLI default, extensions, the ini of the FPM pool, Composer, mise runtimes |
| `updates` | package update plan and updates, automatic updates, inventory and removal of Homebrew packages |
| `tasks` | workers (launchd) and cron jobs |
| `jobs` | the state of background jobs |
| `services` | services and apps (list, start and stop, install and remove) |
| `docker` | containers, images, Compose projects, the app catalog, the data location, turning Docker on and off |
| `system` | the metrics collector, processes, internal and external disks, memory, security, DNS, Tailscale, history retention, `healthz` |
| `hardware` | temperature, fan, power, memory pressure, SMART, the forecast of a full disk, alert thresholds |
| `netmon` | monitoring of Tailscale, the internet, and DNS |
| `traffic` | statistics per site and the WAF page: reads the request log of nginx, counts it per hour, counts signs of an attack (also what `macpanel waf body` found in forms) for the automatic blocking, follows the sites under attack and has the lists of known bad addresses renewed, and passes changes to `macpanel waf` |
| `diskclean` | disk cleanup (`macpanel clean`) |
| `exposure` | services that are open to the home network |
| `firewall` | blocking ports; talks to the root helper through `macpanel firewall` |
| `fwhelper` | the core of the firewall root helper, used by `cmd/fwhelper` |
| `inspect` | the core of `panel inspect`: the OWASP Core Rule Set over forms, JSON, cookies and addresses of public sites, the passes of the check page of a site under attack, the four sockets for nginx and `macpanel`, and its log. `scripts/crs.sh` gets a newer version of the rules |
| `warp` | the Proxy tab and encrypted DNS: connections, WARP, strict mode, All apps, WebRTC, DoH |
| `panelaccess` | the list of devices that may open the panel |
| `overview` | alerts and phone notifications (ntfy, Telegram) |
| `docs` | the documentation inside the panel |
| `web` | static files of the UI |
| `apispec`, `archtest`, `testenv` | the generator of the API spec, the tests of the layer rules, test utilities |

## Patterns

- **Handler**: `func Name(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session)`. Registered once in `internal/server/server.go` (the table `Routes`, the only list of routes). The test `TestEveryRoute` makes sure that every route except `Public` refuses a request without a session.
- **Mutations**: `a.Mutate(args, stdin)`, then `a.Record(...)` (audit). Long actions: `a.StartAsync(...)` (a job, whose result the UI follows).
- **State of a domain**: do not add fields to `core.App`. Use `core.Local[T](a, "key")` with a private struct in the domain package.
- **Responses**: `core.WriteJSON`, `core.WriteError`. Input: `core.DecodeJSON` (size limit, unknown fields are refused).
- **Names**: handlers are exported without the prefix `h` (`auth.Login`). JSON structs carry tags, so the shape of the API does not change when a Go name does.

## Adding a feature

1. Pick the domain. When there is none yet, create `internal/<domain>/` (layer 3; do not import another domain).
2. Write the handler in that package, validate the input there, and do the work through `core`.
3. Register the route in `internal/server/server.go` with the right `Level` (destructive actions: `core.Full` + `RequireStepUp` + typing the name again).
4. A new table or column goes into `internal/store` (schema + migration, without ignoring errors).
5. HTTP tests go into `internal/server/<domain>_test.go` and use `testenv` (the fake `macpanel`); tests of pure functions go into the domain package itself.
6. A new CLI command: see the CLI rules below. UI: a page in `ui/src/features/<domain>`.
7. `make check` has to pass. Update the CHANGELOG.

## Pagination and retention

Lists that are stored in the database (audit, jobs) are paginated on the server with a cursor:

```
GET /api/audit?limit=25&cursor=<next>&q=<text>
-> {"rows": [...], "next": <id or 0>, "total": <how many match q>}
```

- `limit` is 1-200 (default 25); anything else is refused with 400, not silently replaced. `cursor` is the `next` of the previous page; 0 means that there are no more pages.
- A cursor is used instead of an offset because new rows keep coming in at the front; an offset would shift the page while it is being read.
- `q` searches case-insensitively; `%`, `_`, `\` and quotes are treated as plain characters.
- The generic implementation is `store.paged` and `core.PageParams`. New lists use both and do not write their own.
- `/api/jobs` still carries the old key `jobs` next to `rows`.
- Retention (`internal/system/retention.go`): audit 365 days (at least 1000 rows stay), jobs 90 days (at least 200 stay, running jobs are not touched). Pruning the audit log stores the hash of the last removed row as an anchor (`audit_anchor`) in the same transaction; `VerifyAudit` starts from that anchor, so the chain can still be verified.
- Pitfall: there is only one SQLite connection (`SetMaxOpenConns(1)`). Do not call `Setting()` or another query while `rows` is still open; that is a deadlock.

## API and UI

- **One source of truth for routes.** `internal/server.Routes()` is the route table. `cmd/genapi` (package `internal/apispec`) derives `docs/openapi.json` (OpenAPI 3.1) and `ui/src/api.gen.ts` from it, and `err.id.ts` from `internal/core/errtexts.go`. The other way round, the sentences of phone messages (`internal/overview/notify_text_gen.go`) come from the UI dictionary (`alert.*`, `push.*`), so changing an alert text there needs `make gen-api` too. Run `make gen-api` after changing a route or an error message; `make check` runs `api-check` and fails when the files on disk are out of sync.
- **What is generated, honestly.** Paths, methods, path and query parameters, JSON fields, the access level (`x-level`), and whether an API token may call the route (`x-token`). Fields and query parameters are read by `cmd/genapi/inputs.go` from the structs in the handlers, so there is no second list; which fields are required is not marked. Response schemas are NOT generated, because handlers write dynamic maps. Response types are written on the UI side (`get<T>`).
- **Paths are checked at compile time.** `get()` and `post()` in `ui/src/api.ts` only accept `GetUrl`/`PostUrl`. A path with a typo, or a route that no longer exists on the server, makes `tsc` fail. A path that is put together from variables has to be declared `as const` so that it keeps its template literal type.
- **Structure of the UI.** `ui/src/features/<domain>/` holds pure logic (`model.ts`, unit tested), components, and hooks per domain. `pages/*.tsx` puts them together into pages; some older pages still hold their own components. The frame and the menu are in `App.tsx`, page addresses in `route.ts`, styles in `skins.ts` and `skins.css`, texts in `i18n/locales/`.
- **Lists.** `features/list/paging.ts` (pure): filter, cut into pages, merge cursor pages. `ListTools.tsx`: `useListView`, `ListSearch`, `Pager`, `PagedList` for data that is loaded completely. `useCursorList.ts`: cursor pages from the server, with search on the server and a guard against stale answers. A rule that depends on the position of a row (such as "the newest backup may not be deleted") has to use an identity (`newestName`), not an index, because positions change when a list is filtered or paginated.
- **Logs.** `features/logs/LogView.tsx` is the only log viewer (filter, number of lines, follow, copy, download; the contents are always text). A new log uses it by passing a function `load(n)`; `usage.test.tsx` refuses a second viewer. Logs whose file is in a project folder are read through `internal/sites/logs.go`: file names from a fixed list, opened through `os.Root`, at most 1 MB from the end.
- **UI tests.** `vitest` with `jsdom` and Testing Library for interactive components (`*.test.tsx` starts with `// @vitest-environment jsdom`); pure logic stays in the node environment.

## The menu bar app (Swift)

`menubar/Sources` is AppKit without other libraries, built by `scripts/build-menubar.sh` with `swiftc`. `Menu.swift` turns the state into the menu as plain data, and `Watch.swift`, `Links.swift`, `Notices.swift` and `Local.swift` hold the rules; `App.swift` only draws and clicks. So everything but `App.swift` is tested without a screen: `cli/tests/test_menubar_app.py` builds the app, runs `menubar/Tests/main.swift`, and reads the menus of `MacPanel --dump-menu <file.json> --lang id|en`.

The data comes from `internal/menubar`, which only reads caches that the panel fills anyway. `menubar/Tests/summary.json` is checked on both sides, so a field cannot change on one of them alone. The app is installed by `cli/labcli/menubar.py`.

## The `macpanel` CLI (Python)

`macpanel` and its old name `lab` are links to the same file, `cli/lab`. The name in help and errors follows the name that was called. The panel, the schedules and the scripts call `server/scripts/macpanel`. `server/scripts/lab` has to stay: versions before 1.10.0 call it while they update themselves. Since 1.13.0 it runs only for them and for LaunchAgents of MacPanel (`called_by_us` in `cli/labcli/oldname.py`); anybody else gets one sentence with the new name and exit code 1. The panel knows both names in front of an error (`internal/core/cliname.go`, `cutName` in `ui/src/serverText.ts`), because the jobs in the history are older. `cli/labcli/oldname.py` moves the LaunchAgents of an older installation to the new name, and finds the tasks that still use the old one.

```
cli/lab              thin entry point (puts cli/ on sys.path and calls labcli.cli.main)
cli/labcli/
  core.py            foundation: paths, environment, die/sh/stream/lab, site validators (imports no domain)
  cli.py             the ONLY table of commands: build_parser() and HANDLERS
  db*.py             databases, users and privileges, server settings, switching the engine version
  site.py nginx.py apache.py public.py domain.py          sites, public access, the local domain suffix
  publicdomain.py publictunnel.py nameservers.py          permanent public addresses: the domain at Cloudflare, its one tunnel, public DNS
  siteroots.py sitesrc.py detect.py                       folder and PHP of each site, where a site comes from (folder, Git), detecting the kind of project
  php*.py ext.py ini.py composer.py runtime.py            PHP and runtimes
  deploy.py install.py projects.py laravel.py             deploy, quick install, app projects
  gitrepo.py laravelsetup.py                              git with deploy keys and server fingerprints, the first setup of Laravel
  deployrun.py deployhist.py                              running a deploy, its history, and going back
  waf.py             the request log, the rules and the IP list for every site
  badlists.py waflists.py                                 lists of known bad addresses: reading what was downloaded, and the commands
  worker.py cronspec.py launchd.py autosched.py taskhist.py   tasks and schedules in launchd, and the history of their runs
  backup*.py restore*.py setup.py preflight.py uninstall*.py   backup, restore, reinstall, checks before an install, uninstall
  update*.py autoupdate.py pkg*.py dockerupdate.py        updates of Homebrew packages, runtimes, npm and Docker apps
  selfupdate.py updater/                                  MacPanel updates itself; `updater/run.py` runs outside the panel
  panelcmd.py menubar.py                                  the short commands (status, open, restart, logs, update); installing the menu bar app
  clean*.py memswap.py volumes.py volscan.py drives.py    disk and memory
  docker*.py catalogsrc.py dockerapps/                    Docker and the app catalog
  warp.py warpfull.py mihomo.py proxy*.py appproxy.py tun.py webrtc.py securedns.py   proxy and encrypted DNS
  subfetch.py clashyaml.py   download and read proxy subscriptions from sources that are not trusted
  regproxy.py        the local npm registry proxy (`macpanel proxy`)
  undo.py shared_en.py   undoing work that was cut off halfway; shared errors in English
  tunroot/           root scripts of the All apps mode (copied to /Library/MacPanelTun)
  dnslock.py dnsroot/   dnsmasq from files that root owns (`macpanel dns`) and its root scripts (copied to /Library/MacPanelDNS)
  firewall.py exposure.py netcheck.py dnscheck.py tailscale.py hardware.py sysinfo.py services.py redis.py
cli/tests/           pytest: golden help pages, service and database matrices, documents, a smoke test of every command; live tests (MACPANEL_LIVE=1)
cli/panelctl         client of the panel API for scripts and AI agents
cli/panelmcp.py      `panelctl mcp`: the same API as a fixed list of MCP tools, over stdin and stdout
cli/*.sh             scripts that launchd calls (backup, logrotate, the PostgreSQL guard), and addsite
```

CLI rules:
1. `core` does not import a domain, and there are no import cycles at module level. A module may use other modules of its own group (such as `dbcore`, `phpenv`); what two groups use moves to a module below both. Eight old cycles are hidden in imports inside functions: `cli/tests/test_import_graph.py` lists them and refuses new ones.
2. Commands run with a list of arguments through `core.sh` / `core.stream` (no shell). Secrets only go through stdin or a 0600 file, never through an argument.
3. The shape of a command is a contract with the panel (Go) and with AI agents. `cli/tests/test_help_golden.py` compares the whole help tree with a snapshot; change the snapshot (`python3 cli/tests/update_golden.py`) only for a change that is intended.
4. A new command needs a function in the domain module, a parser in a `reg_*` function in `cli.py`, an entry in `HANDLERS`, tests, and then documentation.

## Language

Code, comments, tests, and commit messages are in English. Messages of `macpanel` and errors of the panel are written in Indonesian in the source, and the UI translates them: English texts are in `ui/src/i18n/locales/`. The user guide and the design document exist in both languages; change both together.

## Internal names that stay on purpose

`macminiops` is an internal name, not the name of the product. It is used for the launchd labels `com.macminiops.*` (tasks made by the user have `com.lab.worker.*` and `com.lab.job.*`), the folder `~/.config/macminiops`, `/etc/pf.macminiops.conf`, `/usr/local/libexec/macminiops-*`, and the logs `macminiops-*.log`. Replacing it would mean migrating agents, root helpers, and the contents of backups in every installation, without any benefit for users. New agents and files use the same prefix; do not add another name.
