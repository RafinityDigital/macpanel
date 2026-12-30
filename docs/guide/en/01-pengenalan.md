# Introduction

MacPanel is a web panel for managing a Mac as a development server: websites (nginx), PHP versions, databases, runtimes, workers and cron, deploys, backups, and monitoring. It works like aaPanel/cPanel, but runs natively on macOS without Docker.

## How to access
- Open `https://panel.lab` from a device connected to the private network (Tailscale). From any other network this address is rejected (403).
- Sign in with your username and password, then the 6-digit code from your authenticator app (or one recovery code) if 2FA is on for your account.
- Tick **Trust this device** if you want that device to need only a username and password for 30 days.
- A new phone or laptop shows a certificate warning? See "Opening sites from an iPhone or iPad" in the Websites chapter.

## First steps
While something is still open, the **Start here** card on the **Overview**, below the state of the server, shows the next steps with a button for each. The Quick start chapter has a full example, from an empty panel to an open site. In order:
1. **PHP and a database.** If the installer ran without the recommended packages, install PHP in the **Runtimes** menu and a database engine in the **Databases** menu.
2. **Your first site.** In the **Websites** menu, use **Add site** for a folder you already have, or **Quick install** for a new Laravel, WordPress, Go, Python, or Next.js project. Its address is `https://<name>.lab`.
3. **A database.** In the **Databases** menu, press **Create database**. Its password can be written straight to the project's `.env`.
4. **Backups.** A daily backup is already scheduled, but it is stored on the same disk as the data. Choose an external disk on the **Backups** page, and set an `age` key so that `.env` files and passwords are saved too. The Backups chapter explains how.
5. **Your phone and other laptops.** Connect them to Tailscale, then trust the certificate as described in the Websites chapter.

## Menu map
| Group | Menu | Purpose |
|---|---|---|
| Overview | Overview | Overall status: CPU, memory, disk, network, services |
| Overview | Monitor | 1-hour, 24-hour, and 7-day charts, temperatures and fans, memory pressure, SSD health, top processes, bandwidth |
| Overview | Analytics | Visits to all sites: page views, visitors, sources, countries, browsers, and bots; how long visit logs are kept |
| Manage | Websites | Add, pause, delete, and configure sites |
| Manage | Apps | Services and optional apps |
| Manage | Databases | MariaDB, MySQL, PostgreSQL, Redis |
| Manage | Runtimes | PHP versions, extensions, Node, Go, Python |
| Manage | Docker | Ready-to-install apps, containers, Compose projects, and images (optional, installed from Apps) |
| Manage | Workers and cron | Background processes and scheduled tasks |
| Access and security | Security | Active sessions, sign-in history, trusted devices, devices allowed to open the panel |
| Access and security | WAF | Suspicious requests, the block list, and the rules per site |
| Access and security | Users | Panel accounts: add, role, disable, reset, delete (admin) |
| Access and security | Activity | Action history |
| System | System | Firewall and ports, processes, disk space, memory, Homebrew packages, DNS, Tailscale, proxy |
| System | Backups | Contents, schedule, location, restore test, archive list, cleanup, git repositories with unsent commits, and restore from backup (also from an old Mac) |
| System | Updates | New versions, runtimes, apps, tools, and libraries, with a plan before you confirm; automatic updates (off by default); security holes in project packages; support dates of installed versions |
| System | Settings | Panel name, local domain, appearance, phone notifications and the weekly summary, alert thresholds, API tokens, installation health, how to uninstall MacPanel |
| System | Documentation | This page |

The **Collapse** button below the menu leaves only the icons, which gives the page more room. The name of a menu item appears when you point at its icon. That browser remembers the choice.

The installed MacPanel version is at the very bottom of the menu, unless the menu is collapsed. Click it to open the **About MacPanel** card in Settings.

## Top bar

At the top of every page there are, from left to right:
- **Search** (`Ctrl K` or `Cmd K`): jump to a page, site, service, database, task, or document.
- **Reload** (circular arrow, shortcut **Shift+R**): fetches fresh data for every card on the current page without refreshing the browser. Old data stays visible until the new data arrives; the tooltip shows when it was last updated. It only re-reads: heavy actions such as measuring disk usage again or scans keep their own buttons.
- **Alerts** (bell): badge with the number of unread alerts, red when any is important. Click to open a list with All, Important, and Attention tabs; each row goes to the related page, and the check button marks it as read. **History** shows the alerts of the last 30 days. With no alerts the list shows "All clear".
- **Jobs**: everything the panel does in the background (installs, updates, removals, backups). The badge shows how many are queued or running. Click to open a list with tabs **All, Running, Queued, Done, Failed, Timed out** and their counts; click a row to see its details and output. Jobs keep running on the server even if you close the tab or reload the page. Details are in the Account and security chapter. macOS processes (CPU and memory) are under **System > Processes**.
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

Above a list are filter tabs with their counts; empty tabs are hidden. Examples are the site type on Websites, the service group on Apps, the engine on Databases, and the age on Backups. Filters and the search box work together.

The page buttons can be used with the keyboard: after you reach the first or last page, focus moves to the opposite button.

On a phone, long tables (sites, backups, activity, firewall) appear as stacked cards so the action buttons are not hidden off to the right. A row of tabs wider than the screen can be swiped; on a computer, left/right arrows appear at its ends.

## Folder layout
Everything lives under one root folder (default `~/MacPanel`, which can be changed with the environment variable `MACPANEL_HOME`).

| Folder | Contents |
|---|---|
| `wwwroot/<site>` | Files of each site |
| `server/` | nginx configuration, the panel, the `macpanel` script, supporting apps |
| `backup/` | Database dumps and backup archives |
| `docs/` | The documentation shown in this menu |

## What is deliberately missing
A web terminal and a file manager.

The panel does not run as root. A few features ask for the Mac login password for one `sudo` step: the local domain, the port-blocking helper, Cloudflare WARP, encrypted DNS, and the proxy for all apps. That password is used once and not stored. For anything else that needs `sudo`, the panel shows the command and you run it yourself in Terminal.
