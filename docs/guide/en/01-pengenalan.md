# Introduction

MacPanel is a web panel for managing a Mac as a development server: websites (nginx), PHP versions, databases, runtimes, workers and cron, deploys, backups, and monitoring. It works like aaPanel/cPanel, but runs natively on macOS without Docker.

## How to access
- Open `https://panel.lab` from a device connected to the private network (Tailscale). From any other network this address is rejected (403).
- Sign in with your username and password, then the 6-digit code from your authenticator app (or one recovery code) if 2FA is on for your account.
- Tick **Trust this device** if you want that device to need only a username and password for 30 days.
- A new phone or laptop shows a certificate warning? See "Opening sites from an iPhone or iPad" in the Websites chapter.

## Menu map
| Group | Menu | Purpose |
|---|---|---|
| Overview | Overview | Overall status: CPU, memory, disk, network, services |
| Overview | Monitor | 1-hour, 24-hour, and 7-day charts, temperatures and fans, memory pressure, SSD health, top processes, bandwidth |
| Manage | Websites | Add, pause, delete, and configure sites |
| Manage | Apps | Services and optional apps |
| Manage | Databases | MariaDB, MySQL, PostgreSQL, Redis |
| Manage | Runtimes | PHP versions, extensions, Node, Go, Python |
| Manage | Docker | Ready-to-install apps, containers, Compose projects, and images (optional, installed from Apps) |
| Manage | Workers and cron | Background processes and scheduled tasks |
| System | System | Firewall and ports, processes, disk space, memory, Homebrew packages, DNS, Tailscale, proxy |
| System | Backups | Schedule, location, archive list, cleanup, and restore from backup (also from an old Mac) |
| System | Updates | New versions, runtimes, apps, tools, and libraries, with a plan before you confirm; automatic updates (off by default) |
| System | Activity | Action history |
| System | Settings | Panel name, local domain, appearance, phone notifications, alert thresholds, API tokens, how to uninstall MacPanel |
| System | Security | Active sessions, sign-in history, trusted devices, devices allowed to open the panel |
| System | Users | Panel accounts: add, role, deactivate, reset, delete (admin) |
| System | Documentation | This page |

## Top bar

At the top of every page there are, from left to right:
- **Search** (`Ctrl K` or `Cmd K`): jump to a page, site, service, database, task, or document.
- **Alerts** (bell): badge with the number of active alerts, red when any is important. Click to open a list with All, Important, and Attention tabs; each row goes to the related page. With no alerts the list shows "All clear".
- **Reload** (circular arrow, shortcut **Shift+R**): fetches fresh data for every card on the current page without refreshing the browser. Old data stays visible until the new data arrives; the tooltip shows when it was last updated. It only re-reads: heavy actions such as recounting disk usage or scans keep their own buttons.
- **Jobs**: everything the panel does in the background (installs, updates, removals, backups). The badge shows how many are queued or running. Click to open a list with tabs **All, Running, Queued, Done, Failed, Timeout** and their counts; click a row to see its details and output. Jobs keep running on the server even if you close the tab or reload the page. Details are in the Account and security chapter. macOS processes (CPU and memory) are under **System > Processes**.
- **Theme**: light, dark, or follow the system. On very narrow screens this button moves into the profile menu.
- **Profile**: language, **My profile** (name, avatar, password, 2FA), Settings, and sign out.

## Documentation page

The **Documentation** menu contains this guide. Each chapter has its own icon so they are easy to tell apart.
- **Search** in the box above the chapter list: results are ranked (titles first), showing a snippet of the matching sentence and the number of matches.
- **On this page**: the table of contents of the chapter you are viewing; click to jump to a section (on wide screens it appears on the right and highlights the section you are reading).
- **Previous** and **Next** below the chapter take you to the adjacent chapter.
- Command blocks have a **Copy** button.
- The guide follows the interface language (Indonesian or English).

## Long lists

The lists of websites, databases, workers/cron, and backups have a **Search** box and page buttons (10 rows per page) once they contain enough items (8 or more). Typing several words narrows the results: every word must match, case does not matter, and characters such as `*` or `%` are searched literally. In **Activity**, audit entries and actions are loaded 25 rows at a time; the "Load ... older" button fetches the next batch, and search runs on the server so it covers the whole history, not just the rows already shown.

The page buttons can be used with the keyboard: after you reach the first or last page, focus moves to the opposite button.

On a phone, long tables (sites, backups, activity, firewall) appear as stacked cards so the action buttons are not hidden off to the right. A row of tabs wider than the screen can be swiped; on a computer, left/right arrows appear at its ends.

## Folder layout
Everything lives under one root folder (default `~/MacPanel`, which can be changed with the environment variable `MACPANEL_HOME`).

| Folder | Contents |
|---|---|
| `wwwroot/<site>` | Files of each site |
| `server/` | nginx configuration, the panel, the `lab` script, supporting apps |
| `backup/` | Database dumps and backup archives |
| `docs/` | The documentation shown in this menu |

## What is deliberately missing
A web terminal and a file manager.

The panel does not run as root. A few features ask for the Mac login password for one `sudo` step: the local domain, the port-blocking helper, Cloudflare WARP, encrypted DNS, and the proxy for all apps. That password is used once and not stored. For anything else that needs `sudo`, the panel shows the command and you run it yourself in Terminal.
