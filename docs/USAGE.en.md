# Usage

Panel user guide, English (also shown inside the panel under Documentation when the interface is English). Indonesian: USAGE.md.

---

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

# Quick start: your first Laravel site

From an empty panel to a Laravel site open in your browser. Every step is done in the panel, except DNS and certificates (step 3), which need Terminal on the Mac once.

While something is still open, the **Start here** card on the **Overview**, below the state of the server, lists the same steps, and its buttons take you to the right place. Steps that are done no longer show, so just work from the top.

## 1. Install PHP and Composer
1. Open **Runtimes**.
2. On the **PHP** card, press **Install** next to the newest version. It installs in the background; progress shows in the bottom-right corner and under **Jobs**.
3. On the **Composer** card, press **Install Composer**.

## 2. Install a database engine
1. Open **Databases**. While there is no engine yet, the page shows the **Install a database engine** card.
2. Press **Install** next to MariaDB. Choose MySQL if the server you deploy to uses MySQL. Laravel from **Quick install** uses one of these two.
3. The dialog names the download size, the disk space and the port it will use. Press **Install MariaDB**, and enter your panel password if asked.

As soon as it finishes, the engine shows on that page. The root password is random and stays on this Mac; you do not have to write it down.

If the dialog says that a port is in use, another database is already running, for example from DBngin, XAMPP or Docker. Quit the program it names, then press **Check again**.

## 3. DNS and certificates (once)
This makes `.lab` addresses open on this Mac without a certificate warning.
1. Open **Settings**, then press **Check** on the **Installation health** card.
2. On the lines **DNS for .lab on this Mac** and **Local certificates on this Mac**, press **Copy**, then run the command in Terminal on the Mac. It asks for your Mac password.
3. Press **Check again**. Both lines move to the **Done** section.

If both lines are already under **Done**, skip this step.

## 4. Create the site
1. Open **Websites**, then press **Quick install**.
2. Choose **Laravel**, fill in the **Site name** (for example `my-shop`), then press **Install** and enter your panel password if asked.
3. Wait a few minutes. The panel creates the project folder, a database, the `.env` file, the first tables, and the site. If it fails midway, everything it just created is removed, so you can use the same name again.
4. If you leave the dialog open, the page of the site opens by itself when it finishes. If you closed it, press **Manage** next to the site under **Websites**.
5. Press **Open site**: the Laravel start page shows at `https://my-shop.lab`.

The project files are in `~/MacPanel/wwwroot/my-shop`. Open that folder in your editor and start working.

Already have a project? Use **Add site**. The Websites chapter explains how.

## 5. After the site runs
- **Queues and scheduled tasks.** Open **Workers and cron**. The **Laravel projects** card checks your code and offers **Create scheduler** or **Create worker** when they are needed.
- **Database.** On the **Databases** page, the **Access** button shows the user name and password of the project database.
- **Backups.** A daily backup is already scheduled, but it is still on the same disk as the data. Choose another disk on the **Backups** page.
- **Phones and other laptops.** Connect Tailscale under **System**, tab **Tailscale**, then trust the certificate on that device as described in the Websites chapter.

## If something fails
- **The database install stopped midway.** The message names the last step and the reason, for example the internet connection. Press **Install** again: finished steps are skipped, and existing data is not overwritten.
- **Another package job is running.** The panel does one Homebrew installation at a time. Wait until it finishes under **Jobs**, then press **Check again**.
- **The site does not open.** See **Installation health** in **Settings**. It names the part that failed, the reason, and the command that fixes it.

You can close the **Start here** card at any time, and it is then closed for every account and device. It also stays away once everything has been done. While something is still open, you can show it again from **Installation health**.

# Websites

Every site is served by nginx and reachable at `https://<name>.lab` with a local certificate. Its files are in `wwwroot/<name>`.

## Adding a site
Open the **Websites** menu, then **Add site**. Choose where the code comes from:
- **New folder**: the panel creates a folder in `wwwroot` with one sample page. Delete that page, then put your code there.
- **Existing folder**: choose a folder in `wwwroot` that is not a site yet. The project type (Laravel, WordPress, PHP, static, needs a build, or an app), the served folder, and the PHP version are recognised for you; you can change all of them.
- **Git repository**: the panel clones the code, then creates the site. See the next section.
- **App on a port**: gives an address and HTTPS to an app that you run yourself outside the panel, such as a container.

Site names may contain only lowercase letters, digits, and hyphens. System names (for example `panel`, `db`) cannot be used.

For sites that need `.htaccess`, tick **Serve with Apache** (Apache must already be installed and running in the Apps menu).

## A site from a Git repository
A public repository uses an address like `https://host/org/project`. A private one uses `git@host:org/project`. Addresses that contain a password or token are refused.

A private repository needs two things before the first clone. The dialog walks you through both:

1. **Deploy key.** Press **Create deploy key**, then paste the public key into the repository's settings: **Settings > Deploy keys** on GitHub, **Settings > Repository > Deploy keys** on GitLab. Read access is enough. GitHub refuses one key on two repositories; for the second one, press **Create a key just for this site**.
2. **Server fingerprint.** Compare the one shown with the one the provider publishes, then press **Accept fingerprint**. For github.com and gitlab.com the panel has already compared it. If the server ever answers with another key, cloning and `git pull` stop until you accept the new one.

- The panel uses its own key, not your Mac account's SSH key. The private half is kept in `~/.config/macminiops/deploy` and is never shown.
- The clone runs in the background, and is stopped after 20 minutes or 2 GB. If it fails, the new folder is cleaned up and you can try again with the same name.
- Submodules and Git LFS files are not fetched. Hooks in the repository are not run.
- If it is a Go, Next.js, Node, or Python app, the **Set up the app** step opens once the clone is done. See **Existing Go, Next.js, Node, and Python apps**. If you have closed the dialog by then, continue from **Add site > Existing folder**.
- Cloned code runs as your Mac account. Only clone repositories you trust.

Repositories you cloned yourself in Terminal keep using your Mac account's SSH key. The **Deploy key** card on the Deploy tab moves them to the panel's key, or back. The deploy key is not in the backup: after a reinstall, the card asks you to create a new key and paste it into the repository again.

## Setting up a Laravel project
A Laravel project that was just cloned or copied cannot be opened yet: it has no `.env`, database, or dependencies. The **Set up the Laravel project** card on the Deploy tab shows which steps are done, then runs the rest: `.env` from `.env.example`, a new database, `composer install`, `APP_KEY`, migrations, and `storage:link`.

- An existing `.env` is not overwritten. An `APP_KEY` or database you already filled in is not replaced.
- A database on another server, for example because the `.env` was copied from production, is not migrated automatically. If you do need it, run **php artisan migrate** under **Deploy steps**.
- If a step fails, fix the cause and press the button again. Finished steps are not repeated.
- If the pages use Vite, run install and build under **Deploy steps** afterwards.

## Existing Go, Next.js, Node, and Python apps
An app that runs as its own process is installed with **Add site**. Choose **Existing folder** and press **Continue**, or clone it from a **Git repository**. The **Set up the app** step opens in the same dialog. Supported: Go, Next.js, Python (FastAPI, Flask, Django), and other Node apps such as Express, NestJS, or Nuxt.

The panel reads the folder without running anything in it, then fills in the dialog. You can change every field:

| Field | Description |
|---|---|
| App type and version | You can choose from the versions installed on the **Runtimes** page |
| Build command | Leave empty if the app needs no build |
| Start command | The app gets its port number in the `PORT` variable, or write `{port}` in the command |
| Port | Empty means it is chosen for you. Fill it in if the app always uses the same port |
| Database | A new one can be created. The database settings that are recognized in `.env` are filled in for you |
| .env settings | Taken from the example file, such as `.env.example`. **Generate** fills in a secret of the app itself, like `SESSION_SECRET` |

Press **Install**. The panel installs the packages, runs the build, runs the app as a worker, checks that it answers, then creates `https://<name>.lab`. After that the site works like a project from **Quick install**: the Deploy, Branches, and .env tabs work, and deleting the site also stops the app.

- What is already filled in in `.env` is not changed, and its contents are not shown. The dialog only names the settings that are in the example file but not in `.env`.
- The contents of `.env` are not recorded in the job history or the audit log.
- Database migrations are not run. If the app needs them, run them on the Deploy tab once the site exists.
- If it fails, the message names the step that failed. The new worker and site are cleaned up, but your code stays. Fix the cause and press **Install** again, or try again later from **Existing folder**.
- The commands run without a shell, so signs like `&&`, `|`, and `$` cannot be used. Put the command in a script in `package.json`, then enter `npm run <script name>`.
- If there is a warning that the app accepts connections from every network, other devices on your home network can open it directly on its port. Change the code so that it listens on `127.0.0.1`.
- The app runs as your Mac account. Only install code you trust.
- Projects that only use Yarn or Bun, and other languages such as Ruby or Rust, are not supported yet. Run them yourself, then add a site with **App on a port** as the source.

## Quick install
The **Quick install** button creates a complete Laravel or WordPress project: folder, new database, `.env` or `wp-config.php` file, and the site. You can choose MariaDB or MySQL. If it fails midway, everything newly created is cleaned up automatically.

## New Go, Python, and Next.js projects
In **Quick install**, choose **Go**, **Python**, or **Next.js**. The panel creates:
1. A project folder containing a working app skeleton (Go: `net/http`; Python: a `.venv` virtualenv and `app.py`; Next.js: `create-next-app` with TypeScript, App Router, and pnpm).
2. A **worker** (a background process under launchd) that runs the app on `127.0.0.1` at an automatically chosen port (3100-3999) or a port you specify, and comes back if it dies, also after the Mac restarts and you log in.
3. A proxy site `https://<name>.lab` that forwards to that port.

The runtime version (Go, Python, Node) can be chosen; leaving it empty means the default version from the **Runtimes** menu. The app listens only on `127.0.0.1`; the only way in is nginx. If any step fails (for example the build, or the app does not respond), the newly created folder, worker, and site are cleaned up automatically.

The **Deploy** tab recognizes these projects, and also apps installed from an existing folder: Go runs `go build`, Python runs `pip install -r requirements.txt`, Next.js and Node install and build with pnpm or npm, and then **Restart the app (worker)** restarts its worker. Deleting the site also stops and deletes its worker. App logs are in the **Workers and cron** menu.

For an existing project, see **Existing Go, Next.js, Node, and Python apps** above.

## Local domain (site suffix)

Every site uses one global suffix, `.lab` by default. It is set under **Settings > Domains** and is the reference for nginx, certificates, local DNS, the panel and this guide (wherever `.lab` is written, read it as your suffix).

To change it, press **Change suffix** and follow three steps:

1. **Choose.** Pick a suggestion (`.lab`, `.test`, `.internal`, `.home.arpa`) or type your own. The panel rates it instantly: *Recommended*, *Careful* (needs an agreement checkbox) or *Rejected*. A suffix is rejected when the system reserves it (`.local` clashes with mDNS, `.localhost` only works on this Mac) or when it is a real internet suffix or one browsers force to HTTPS (`.dev`, `.app`, `.com`, country codes).
2. **Review.** A table shows each site's new name, what is rewritten, the `.env` files and Docker apps you need to adjust, and the split DNS values for Tailscale.
3. **Confirm.** Retype the new suffix and enter your sudo password (used once for dnsmasq and `/etc/resolver`, not stored).

What happens: the old configuration is backed up, certificates are reissued, nginx and dnsmasq are rewritten, and the panel restarts briefly. During the **transition** the old and new names are served side by side so devices that are not ready are not locked out. If anything fails midway, every file is restored automatically.

Once you are signed in at the new address and every device uses the new suffix, press **Finish** to switch the old name off. While the transition is unfinished, **Roll back** brings the old name back; if the panel does not open, run `macpanel domain rollback` in Terminal on the Mac. Settings you changed and sites you created during the transition are kept.

Not changed automatically, and reported at the end:

- **Tailscale DNS** for laptops and phones: add split DNS in the Tailscale admin console with the values shown.
- Project `.env` files (e.g. `APP_URL`): the panel only names the file and key, and never reads or shows the values.
- **Docker apps** that store the domain name: the name in the compose file is replaced, but the app needs a restart.

Login sessions do not carry across domains, so sign in again at the new address.

## Opening sites from an iPhone or iPad
Site certificates are issued by a local CA (mkcert) on the Mac, so other devices show a warning until they trust that CA. You do this once per device:

1. Connect the device to the private network (Tailscale) and make sure Split DNS for `.lab` is set up.
2. In Terminal on the Mac, run `mkcert -CAROOT` to see the folder, then send the file `rootCA.pem` to the device, for example with AirDrop.
3. On the iPhone or iPad, open the file, then install it under **Settings > General > VPN & Device Management**.
4. Turn on trust under **Settings > General > About > Certificate Trust Settings**. Without this step the warning stays.

Never share `rootCA-key.pem` from the same folder. Anyone who has it can create fake certificates that all your devices trust. Install the certificate only on devices you own.

To open the panel like an app, open `https://panel.lab` in Safari, press **Share**, then **Add to Home Screen**. Sign in once more there if it asks.

## Per-site settings
Click a site name to open its tabs:
| Tab | Purpose |
|---|---|
| General | Uptime of the site (see below), PHP version, folder or port, routing preset (Laravel, WordPress, static, SPA), upload limit, read timeout, force HTTPS, gzip |
| Domain | Additional domains, up to 10. `name.lab` names get a local certificate. Any other name (e.g. a Tailscale Funnel name) is accepted without a certificate and needs your confirmation that the site may become public, because the Tailscale restriction does not stop Funnel traffic |
| Access | Basic auth users and IP limits |
| .env | View and edit the `.env` file (requires re-verification; the last 3 backups are kept), and compare it with `.env.example` |
| Traffic | Visits from today up to 1 year: page views, visitors, sources, countries, browsers, bots, errors, the slowest and the failing pages, and the latest requests. All sites at once: menu **Analytics** |
| Deploy | Pull code from git, composer, npm/pnpm, migrations, Laravel cache, worker restart; also the history of deploys and undoing them, the Laravel setup, the deploy key, and the GitHub webhook |
| Branches | Test copies, to try a Git branch at an address of its own (see below) |
| Rewrite | Rewrite and redirect rules |
| SSL | Certificate expiry and the **Reissue certificate** button |
| Public | Public access over the internet, with or without a time limit (see below) |
| Pages | Maintenance mode and error pages of your own (see below) |
| nginx config | Configuration editor with version history and a test before applying |
| Queue | Failed jobs and the latest errors (Laravel sites only, admins only; see below) |
| Log | nginx access and error logs, the app's own log, and PHP errors (see below) |

System sites have no Deploy, Branches, Public, and Pages tabs. The **Clone** button is at the top of the site page; the pause button is in the site list.

The **Log** tab only offers the kinds that site has:
- **nginx access** and **nginx errors** are there for every site, and include visits through its public address. The regular checks of the panel itself are left out.
- **App** is the newest file in `storage/logs` (Laravel), or `wp-content/debug.log` (WordPress, when `WP_DEBUG_LOG` is on). A log folder that is a symlink out of the project folder is not opened.
- **PHP** holds that site's PHP errors from the log of the PHP version it uses.

The access log keeps no passwords and keys that stand in an address. A value that is named like a secret, such as `token`, `password`, `key`, or `code`, is written as `***`, and so is a one-time key in an address like `/reset-password/...`. An address longer than 1,000 characters is cut. An unusual name can be missed, and nginx writes its error log as it is, so a full address can still show up there.

The app and PHP logs are only for admins and for accounts whose role may view that site, because they can hold visitor data. Passwords and tokens that are recognized are masked. For Go, Next.js, Node, and Python, the log is under **Workers and cron**.

The **Queue** tab is there for Laravel sites:
- **Failed jobs** lists the name of each job, the reason, and when it failed, without opening its data. **Try again** puts it back into the queue, **Delete** drops it from the list. Jobs that send email or payments may send them twice, so read the reason first.
- Above the list it says how many jobs are waiting and which worker runs them. Without a worker no job runs; create one in **Workers and cron**.
- With `QUEUE_CONNECTION=sync` there is no queue: jobs run right away while the page loads.
- **Latest errors in the app log** lists the same error once and counts it, from the newest file in `storage/logs`.
- From Terminal: `macpanel laravel queue show|retry|forget <site> [id]`.

Apache sites have no form yet in the General, Domain, Access, and Rewrite tabs. Configure them with `.htaccess` in the project folder. To change the folder or PHP version, delete the site and add it again with the same name; the project folder is not deleted.

A configuration that fails `nginx -t` is not applied.

## Uptime of a site
The panel checks every site once a minute and records whether it answered. The result is in the **Uptime** card on the General tab, for the last 24 hours, 7 days, 30 days, or 90 days. There is nothing to turn on, and the records are kept for 90 days.

- A site counts as **down** when it does not answer or returns a 5xx error, which is also what down means in the list of sites and in Alerts. A 4xx error, for example a site that asks for a password, still counts as up.
- An **outage** starts after two failed checks in a row, and its start time is the first failure. A single failure, for example while nginx reloads, only lowers the percentage.
- The percentage is rounded down, so 100% means that not one check failed.
- **Not recorded** means that there was no check: the Mac or the panel was off, the site was paused or in maintenance mode, or it was waiting for a Docker that is stopped. That time counts neither as up nor as down, and an outage that was going on ends at its last check.
- A full column means that the site always answered, a striped part on top of it means that some checks failed, and a pale column means not recorded. Point at a column to see its numbers.
- What is checked is the front page of the site, from this Mac itself. A broken internet connection, DNS, or Tailscale does not show here. These checks are not counted in Traffic, Analytics, or the WAF.
- Deleting a site deletes its records too.

## Cloning a site
**Clone** copies the project folder (without `.git`, `node_modules`, and logs) to a new site with a separate new database. Tick **Also copy the database contents** if you need the data too.
- Basic auth users and IP limits of the source site are not copied. Set them again in the Access tab.
- If the panel does not recognize the project's database settings, the copy still uses the source database. The result of the clone says so; change it before you use the copy.
- Only the main database gets its own copy. Other database connections in `.env` (for example for logs or an archive) still point to the source site's database; change them before you use the copy.
- Go, Python, and Next.js projects cannot be cloned yet.

**Keys of outside services.** So that the copy cannot send email or bill real customers, these keys are emptied in the `.env` of the copy:
- **Email**: SMTP servers and services such as Mailgun, Postmark, and Resend. Laravel is set to `MAIL_MAILER=log`, so its email is only written to the log. Email that already goes to this Mac (`127.0.0.1`, `localhost`, or Mailpit) is left alone.
- **Payments**: Midtrans, Xendit, Doku, Tripay, iPaymu, Duitku, Stripe, PayPal, and the like.
- **Cloud storage**: AWS and services that use S3, Cloudinary, Google Cloud, FTP, and the like.
- **SMS, WhatsApp, and push messages**: Twilio, Fonnte, Wablas, Firebase, OneSignal, Pusher, Telegram bots, and the like.

Other `.env` files in the project, such as `.env.production` and `.env.local`, are treated the same way. `APP_KEY`, the app's own secrets, and ordinary settings do not change, and the `.env` of the source site is not touched. Features that use those services fail in the copy until you fill in test keys on the **.env** tab.

When it is done, the panel shows the names of the keys that were emptied. Under **For you to check** are the names of keys that look secret, but of which it is not known what they are for; those still work. The panel only shows names, never what is in them. It cannot find keys that are written in the code itself.

Schedules inside a MariaDB or MySQL database (EVENT) are created switched off in the copy. To turn one on: `ALTER EVENT name ENABLE;`.

**WordPress.** The keys of email and payment plugins are in the database, so they are copied and still work. The schedules of WordPress also run without you opening the site. Before you try the copy:
1. Press **Pause** on the copy in the list of sites.
2. In the project folder of the copy, rename `wp-content/plugins` to `wp-content/plugins-off`.
3. Resume the site, sign in to the admin page of the copy, and open the **Plugins** menu. WordPress turns off every plugin whose files it cannot find.
4. Rename the folder back to `plugins`, and activate only the plugins you need. As soon as a payment or email plugin is active, replace its keys with test keys.

## Trying a branch in a test copy (Branches tab)
A test copy runs one Git branch at an address of its own, such as `https://toko-fix-ongkir.lab`, with a separate folder and database. The site itself does not change. Use it to try a change before you merge it.

Press **Create copy** on the **Branches** tab, then choose:
- **Branch.** Only branches in the repository of that site are listed. Branches from forks are not.
- **Database content.** **Copy the data** takes the data as it is now, including real customer data. **Start empty** only creates the tables with the project's migrations; WordPress starts with its installation page. A database on another server or larger than 4 GB can only start empty.
- **Uploaded files.** They come along when you copy the data, and not when you start empty. You can change that tick.

The site can be Laravel, WordPress, other PHP, static, Go, Python, or Next.js, as long as it uses Git. Apache sites and sites with more than one database are not supported yet. There can be 5 copies per site and 10 on this Mac, and a copy is refused when it would leave less than 10 GB of free disk space.

**What is off in every copy**
- Keys for email, payments, and other outside services are emptied in `.env`. The page of the copy lists their names. To try one, fill in a test key in the **.env** tab.
- Schedules and queues do not run.
- The app cannot reach the internet, so keys stored in the database or the code are of no use either.

Installing packages and building do need the internet, and run code of that branch too. Your home folder, the other sites and the passwords that MacPanel keeps stay closed, so a private package with a `git@...` address cannot be installed in a copy; use a token. What can still be read in your home folder are the caches and settings of the package managers, and that token is among them. So only make copies of branches from people you trust. A link (symlink) in a branch only works when it leads to another folder of that branch.

In WordPress, the menus and pages of a copy use the address of the copy. A full link that you wrote inside a post still leads to the original site, so look at the address in the browser before you change something from there.

**Updating**
- A push to a branch that has a copy updates that copy. The switch **Automatic updates** turns this off. A push to another branch, a pull request, or a fork never creates a new one.
- This uses the webhook of the site, so one webhook on GitHub is enough. If only the copies have to follow a push, create the webhook on the Deploy tab and untick **Enabled**.
- The **Update** button does the same without a push. You can change what runs under **Steps of an update**.
- If an update fails, the code and database of the copy go back to the previous version, and the list says why.
- **Copy data again** on the page of a copy replaces its database and uploaded files with what the original site has now.

**The page of a copy.** Press **Manage** to open it. You can update and remove the copy there too. It only has what applies to a copy: `.env`, traffic, the public address, and logs. Everything else follows the original site.
- **Outgoing connections** (admin only) lets the app in that copy reach the internet for 1 hour, for 8 hours, or until you turn it off. Meanwhile real keys in the database or the code work again, so real email and payments may be sent.
- **The public address** (admin only) works like that of a normal site. When the copy has real data or uploaded files, the page says so first.

**Removing.** **Remove** deletes the folder and database of a copy for good and closes its public address. A copy that was not opened and got no push for 14 days is mentioned in Alerts; press **Mark as in use** to postpone that. Copies are never removed on their own.

Copies are not part of a backup, their uptime is not checked, and Analytics does not count them. An account with the right **Test copies** can create, update, and delete copies of the sites picked for it. It can only copy the data when an admin picked that database for it on the Users page; without that the copy starts empty.

## Pausing and deleting
- **Pause** switches the site off for a while without deleting its files. Whoever opens its address sees a page that says **This site is paused**. The page of a paused site has a **Resume** button and a **Delete site** card. The **Traffic** and **Log** tabs can still be opened; the other tabs come back once the site is active.
- **Delete** removes the configuration, certificate, webhook, and basic auth users. You must retype the site name.
- The test copies of the site are deleted too, with their folders and databases. The dialog names each of them.
- The project folder and its database stay. Tick **Also delete its folder** to remove the folder too: it is moved to `backup/replaced`, and can be restored or deleted for good under **Add site > Existing folder**. If there is not enough disk space to keep it, the dialog says that the folder is deleted for good right away.
- A folder that another site, worker, or cron job still uses, and a folder outside `wwwroot`, cannot be deleted this way.
- Pausing or deleting a site also closes its public access. The permanent address of a paused site opens again by itself when the site is resumed.
- System sites cannot be paused or deleted.

## Error pages and maintenance mode (Pages tab)
When nginx itself refuses or fails, visitors see a page that explains what happened: the address does not exist (404), access is closed (403), the file is too large (413), too many requests (429), or the app does not answer (502, 504). It is in the language of the visitor's browser, Indonesian or English, and follows the light or dark mode of the device. Error pages of the app itself, such as the 404 of Laravel, are not replaced.

- On devices on your Tailscale the page also names the cause and has a link to the panel. Visitors from the internet never see that part.
- Every page has a **request number**, except the page of a paused site: visits to it are not recorded. When a visitor mentions it, look it up under **WAF > Summary > Find a request number** to see which page they opened and why it was refused.
- **Maintenance mode** shows visitors a page that says **This site is under maintenance**, with your text. Devices on your Tailscale, also those of colleagues, still open the site as usual. So this mode only makes a difference on a site that is open to the public.
- **Error pages**: press **Replace** to use HTML of your own for 403, 404, 502 or 503. Its styles and pictures have to be inside that HTML, at most 64 KB. `{site}`, `{code}` and `{request}` are filled in automatically. The 502 page is also used for 504, and the 503 page also for maintenance mode.
- **View** opens the page the way a visitor sees it, without changing the site.
- An `error_page` that you write yourself on the configuration tab still wins. Write it before the `include` of `tailnet_only.conf`.

## Public access (Public tab)
The **Public** tab opens a single site to the internet through Cloudflare, for people outside your private network. Install **Cloudflare Tunnel** first from the Apps page, then choose the kind of address:

| | Temporary address | Permanent address |
|---|---|---|
| Example | `https://random-words.trycloudflare.com` | `https://shop.example.com` |
| Good for | Testing | Lasting use |
| What you need | Nothing | Your own domain at Cloudflare, set up once |
| The address | Changes every time it is turned on | Does not change |
| Time limit | 30 minutes to 24 hours, or none | None |

True for both:
- Without a password, anyone who knows the address can get in. When its contents are not for everyone, make sure the app has its own login, or turn on **Ask for a password at the public address** (see below).
- **What Cloudflare can see:** every visit through a public address passes through Cloudflare, and is decrypted there. So Cloudflare can read its contents, including passwords that visitors type. Visits through Tailscale do not pass through Cloudflare.
- **Always use https** is on for every site. Visitors who open `http://` are sent to `https://` at the same address, before the password of the site is asked for. When you turn it off, the `http://` address works as well and a password sent there can be read on the visitor's network. Turn it off only when a tool cannot use https. The choice is kept when the address is closed, and can be made before the site is opened. A temporary address always uses https, because Cloudflare itself redirects it.
- Each site has its own local listener, so only that site is exposed. System sites and proxies to internal services are refused. Hidden files (`.env`, `.git`) are always refused.
- Basic auth, IP limits and the WAF of the site also apply at its public address.
- At a public address, what visitors send in forms is checked too. At first, what looks like an attack is only logged. The setting is on the **Form contents** card (see the chapter Accounts and security).
- A site has one kind of address at a time. **Turn off now** closes it at any moment. Apache sites are not supported yet.
- When the site is flooded with requests, turn on **Under attack** on the same tab: the browser of every visitor is checked before the site opens (see the chapter Accounts and security).
- All public addresses can be closed at once with **Emergency mode** on the WAF page (see the chapter Accounts and security).

### The check before a site is opened
Above the button that opens the site, the panel checks it and shows what needs fixing, with the way to do it. The check only advises: the site can be opened anyway.

| What is checked | Why it matters |
|---|---|
| Debug mode is on | Error pages can show code and the database password |
| `APP_ENV` is still `local` | Some packages open their development tools |
| The site uses a database administrator account | If it is broken into, every database on this Mac is open |
| Secret files (`.env`, `.git`) can be read | They hold your passwords and code |
| Files that anyone can download | For example a `.sql` dump, a `.zip` archive, `phpinfo.php`, or an Adminer left behind in the site folder. An archive that a page, script, or stylesheet of the site itself names does not count, because it is part of the site |
| The design still comes from `npm run dev` | Visitors see a page without its design |
| The WAF only logs, or is off | Attacks still reach the app. The button **Change to Block** is right there |
| Automatic blocking is off | An attacker can keep trying. The button **Turn on** is right there |
| No password | Only a notice; it is normal for a site that is meant for everyone |
| The site is not isolated yet | If it is broken into, its code can read other files on this Mac |

What is already fine is summed up in one line. What could not be checked is not called fine.

### A password at the public address only
Turn on **Ask for a password at the public address** when the site is only for certain people, such as a client who reviews your work. Visitors from the internet are asked for a name and password, while the `.lab` address still needs no password.

- When there is no user yet, add one right there. The password is asked for as soon as the user is saved. The users are the same as on the **Access** tab.
- Outside services that call this site, such as payment webhooks, are asked for the password too. Do not turn it on for a site that receives such calls.
- While it is on, the public address always uses https.
- This choice and its users come along to a cloned site, to a test copy, and to a site restored from a backup.
- A site that is already locked on the **Access** tab asks for a password at every address, so it does not need this switch.

### Isolation of a site
A site that is open to the internet can be broken into through a hole in its code or in a package that it uses. Without isolation, the attacker's code runs with the rights of your account and can read all your files. With isolation, the code of that site can only:

- read and change the folder of the site itself;
- use the database, Redis and Mailpit that its settings named when the isolation was turned on;
- reach the internet.

Your private files, other sites, the panel, SSH keys, the Keychain and the backups are closed to it. This covers the PHP, the app, the workers, the cron jobs and the deploys of that site.

**When it is on**
- The switch **Isolate this site** is on from the start when you open a site. The site restarts for a moment. If it cannot run isolated, everything goes back to how it was and the public address is not opened.
- Sites that were open before MacPanel 1.15.0 are not changed on their own. Turn it on in the **Isolation** card, at once or with **Start trial**. During the 7 days of the trial, reading outside the folder of the site and connecting to other programs on this Mac is only noted. Writing outside its folder, SSH keys, the Keychain, the secrets of the panel and the backups are refused from the start. After 7 days the isolation is complete, or sooner when you press **End trial**.
- Isolation stays on after the public address is closed, until you turn it off.

**When something is refused.** The **Isolation** card shows which program was refused, and what it tried to open. **Allow** opens only that folder or that port, and **Revoke** closes it again. SSH keys, the Keychain, the secrets of the panel and the backups can never be allowed. When you move the site to another database or Redis, allow the new port here.

**What changes for an isolated site**
- A deploy still fetches the code with the deploy key. Installing packages and building are isolated too, with the internet open. So a private package with a `git@...` address cannot be installed; use a token.
- A link (symlink) in the served folder only works when it leads to another folder of the same project, like `public/storage` in Laravel. PHP inside such a linked folder is not run.
- When a site that uses PostgreSQL is isolated for the first time, PostgreSQL on this Mac starts to ask for a password for replication. Homebrew leaves that without a password, so the contents of every database could be copied. The old settings are kept next to `pg_hba.conf`. If you have a tool that copies the whole server through `127.0.0.1`, give it a password.

**Its limits**
- Isolation uses the sandbox that is part of macOS. Every time the site starts, MacPanel first tries whether the restrictions really hold, and does not start the site when they do not. Nobody has deliberately searched for a way out of this isolation yet, so treat it as an extra layer. Keep the site and its packages up to date.
- What belongs to the site itself is not protected: its code, `.env`, database, and the keys of outside services in them.
- When the site uses a database administrator account, every database on that server is open to it. Create an account for the site on the Databases page.
- Redis on this Mac is shared. A site that uses it can read the Redis data of other sites.
- While the internet is open, the code of the site can also reach devices on your home network and in your Tailscale network, because macOS can only limit ports.
- Installing packages and building can write to the caches of the package managers (npm, pnpm, Composer, Go), which other projects use too.
- Apache sites, sites on an external disk and apps that MacPanel does not run cannot be isolated yet. A static site cannot be isolated. For visitors that is not needed, because no program runs. But the build during a deploy runs the code of the project with your Mac account, without isolation, so only deploy code that you trust.
- A site that runs Chrome without a screen, for example to make PDF files, may not be able to run isolated. This has not been tested.

### Temporary address
- Tick the confirmation, choose a time limit, then **Open to the public**. The random address appears and can be copied right away.
- **Waiting for Cloudflare** means that the address exists, but Cloudflare has not announced it to the internet yet. This usually takes up to 15 minutes, and the page changes when it is done. The time limit only starts once the address opens. Do not turn it off and on again: the address changes and the wait starts over. Do that only when it still does not open after 30 minutes.
- The time limit can be changed while the site is open, with **Change the time limit**. The new time is counted from now and the address stays the same. A tunnel opened before MacPanel 1.4.0 has to be turned off and opened again once.
- Cloudflare offers these for testing: no guarantee that they stay up, at most 200 requests at once, and no Server-Sent Events (SSE).
- With a time limit, access closes by itself when the time runs out and does not come back after the Mac restarts.
- With **No time limit** it stays open until you turn it off. When the tunnel is lost, or the Mac restarts and you have logged in, access comes back by itself. The address is always a new one; the panel shows it in Alerts for a day and sends it to your phone when ntfy or Telegram is on.
- The number of sites that can be public at the same time is not limited (one `cloudflared` process each).

### Setting up the public domain
An admin does this once, in **Settings > Domains**, on the **Public domain** card. One MacPanel uses one domain.

1. Enter your domain, for example `example.com`, then **Save domain**. The panel checks whether the domain already uses Cloudflare.
2. Press **Start Cloudflare sign-in**, then **Open Cloudflare**. Sign in, choose the same domain, and press Authorize. The link works for 15 minutes; when it has run out, start again.
3. Come back to the panel. The page moves on by itself when the domain is ready.

DNS records that your domain already has are never overwritten. MacPanel only adds records for the addresses you open, and only deletes records it made itself.

### A domain that is not at Cloudflare
The **Public domain** card shows the nameservers in use now. Nameservers are the service that keeps all addresses of your domain, and this has to move to Cloudflare:

1. Create an account at `dash.cloudflare.com`, then add your domain with the free plan.
2. Copy all the old DNS records to Cloudflare, above all the ones for email (MX and TXT). Anything you leave out stops working, so compare them one by one.
3. Where you bought the domain, replace the old nameservers with the two from Cloudflare.
4. Wait until the change takes effect, which can take up to 24 hours, then press **Check again**.

### Permanent address
1. On the **Public** tab of the site, choose **Permanent address**.
2. Fill in **Name**. It starts with the name of the site; `shop` becomes `https://shop.example.com`. Use lowercase letters, digits and hyphens, without dots.
3. Tick the confirmation, then **Open the permanent address**. A new address can take a moment before it opens on every device.

- Other sites are opened the same way with another name. The domain does not have to be set up again. The list of open sites is in **Settings > Public domain**.
- A name that another DNS record already uses is refused. Choose another one.
- A permanent address stays open until you turn it off. After the Mac restarts and you log in, the same address comes back.
- Opening a permanent address closes the temporary address of that site. Not the other way around: turn off the permanent address first.
- At first the WAF only logs attacks. For a site that stays open, switch it to blocking in **WAF > Per site**.

### Closing and disconnecting
- **Turn off now** on the Public tab closes one site and deletes its DNS record.
- **Disconnect** in **Settings > Public domain** closes all permanent addresses and the GitHub webhook, then removes the Cloudflare sign-in from this Mac. You must retype the domain name. The sites themselves are not deleted.
- When a DNS record cannot be deleted automatically, the panel names it. That address only shows an error until you delete it: open `dash.cloudflare.com`, choose the domain, open DNS, and delete the row.

## A failed deploy goes back by itself
Before it changes anything, a deploy notes the current commit and copies what git does not hold: `vendor`, `node_modules` and the build output. On an APFS disk these copies are instant and take almost no space.

When a step fails, or a site that answered before gives a 5xx error after the deploy, the code and the build output go back to the previous version, and FPM and the workers are restarted. This also applies to deploys through the webhook.

- **Deploy history** on the Deploy tab shows the last 20 deploys. The five newest can be taken back with **Undo this deploy**; later deploys are undone too. The undo itself can be undone.
- The **database** is copied before new migrations run, but it never comes back by itself, because data stored since then would be lost. Use **Restore database** when you really need it; the current contents are saved first. When the copy cannot be made, the migrations do not run.
- A database that was not created through the panel, or that is on another server, is not copied. The deploy log says so.
- An account with the right **Deploy** can run migrations when the database of that site was picked for it on the Users page, or when the account in `.env` of the site can open the database itself. Otherwise a deploy with migrations is refused before anything changes. **Restore database** is only for databases that were picked.
- Uncommitted changes in the project folder are kept. When they clash with the old version, the code is not put back and the history shows **Failed, not put back**.
- After you make a commit of your own in the site's folder, older deploys can no longer be undone from the panel, so that your commit is not lost.

## Deploy webhook (GitHub)
With a webhook, every push to the branch you choose runs the deploy steps you have set.

1. In the Deploy tab choose the branch and the steps, then press **Enable webhook**. Copy the secret; it is shown only once.
2. Turn on **GitHub webhook** in **Settings > Public domain**, once for all sites. This needs a public domain (see **Setting up the public domain** above). Only the webhook receiver opens to the internet; the panel does not.
3. In GitHub open Settings, Webhooks, Add webhook. Fill in Payload URL with the address shown on the Deploy tab, for example `https://hook.example.com/hook/shop`, choose `application/json`, and enter the secret.

- Without a public domain the receiver listens on `127.0.0.1:9101` only. You can still open that port yourself in another way, for example with Tailscale Funnel; open only that port.
- Every request's signature is checked. Invalid requests are answered with 404, then with 429 after 5 of them in 15 minutes. Valid requests are always accepted.
- A push that arrives while a deploy is running is deployed once afterwards. A push that was not finished when the panel restarted is resumed, unless it is more than 24 hours old.
- A push to a paused site is not deployed.
- The same webhook updates the test copies on the **Branches** tab.
- Laravel queue workers keep running the old code until they are told to restart. Include the `php artisan queue:restart` step; the panel ticks it for you when the project has a queue worker.

# Databases

All database servers listen only on `127.0.0.1`; none are exposed to the network.

| Engine | Port | Notes |
|---|---|---|
| MariaDB | 3306 | The default MySQL/MariaDB port; the default engine when creating a new database |
| MySQL | 3307 | Runs alongside MariaDB |
| PostgreSQL | 5432 | |
| Redis | 6379 | Loopback only; password optional (see the Redis section) |

## Installing a database engine or Redis
An engine that is missing has an **Install** button on this page, and under **Apps**. One engine is enough to start.

The dialog names the download size (read from Homebrew), the disk space, the port, and whether existing data is used again. If another program is using the port, its name is shown there and nothing is downloaded. Quit that program, then press **Check again**.

The installation runs in the background and the engine shows as soon as it finishes. The root password is random. Existing data is not overwritten. If it stops midway, the message names the last step; press **Install** again to continue.

From Terminal: `macpanel setup db mariadb` (also `mysql`, `pgsql`) and `macpanel setup redis`.

## Connecting from your app

Clients that connect via `localhost` use the `/tmp/mysql.sock` socket, which points to MariaDB. For MySQL, use `127.0.0.1` with port 3307.

## Changing the database engine version

The **Database engine versions** card on the Databases page shows PostgreSQL, MariaDB, and MySQL. The **Change version** button opens a list of versions: the one that is **Active**, those that are **Installed**, those that are **Available**, and older ones (not selectable; downgrading is not supported).

Two options:

- **Install and rehearse**: installs the target version if it is not present, then rehearses on a copy of your data. The original data is only read, and the active version does not change. Safe to try at any time.
- **Install, rehearse and switch**: once the rehearsal passes, the panel freezes writes (apps can only read while the data is copied and verified), swaps the service, then verifies again.

Good to know:

- There is a **write pause** during the copy. Do not shut down the Mac or close MacPanel until it finishes.
- A failure anywhere (data mismatch, service does not come up) means the old version is automatically started again and the freeze is lifted.
- The old version's data is **not deleted**. The dump used for the move (it contains password hashes) is kept in `backup/db-switch-*`; delete it yourself once you are sure.
- The button is always available, but it still asks for re-verification and for you to type the target formula name. **Make a backup first** (Backups page), preferably to an external disk.
- After the move, MySQL runs through launchd (`com.macminiops.mysql`), no longer through `brew services`.

If MacPanel or the Mac stops in the middle of a version change, run `macpanel db recover` in Terminal. Without `--yes` it only diagnoses (stale lock, writes still frozen, service down, configuration pointing to the new version, leftover folders). With `--yes` it restores the old version without deleting anything. If the configuration already points to the new version and the service is **responding**, it deliberately changes nothing and asks for your decision, because automatically rolling back could lose writes made on the new version.

The terminal commands are in the macpanel commands chapter (`macpanel db versions`, `macpanel db upgrade`, `macpanel db rehearse`, `macpanel db switch`).

## Creating a database
Go to the **Databases** menu, then **Create database**. The panel creates a database and a user with the same name, along with a random password. The password is stored in the project's credentials file and can only be viewed with the **Access** button after re-verification; optionally it is written to the `DB_*` keys in the project's `.env`.

For Laravel, fill in `.env` as follows (change `DB_PORT` to match the engine):
```
DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
```
The `mysql` driver is used for both MariaDB and MySQL.

## Per-database actions
- **Size** of each database appears next to its name (data plus indexes, read from the engine; if it cannot be read the list still shows, without sizes).
- **Dump**: saves `<name>-<engine>-<time>.sql.gz` in `backup/db`.
- **Restore**: restores from that database's dump or from a `.sql` or `.sql.gz` file you upload (256 MB at most). It only works on an **empty** database; existing data is never overwritten. For a database that already has data: **Delete** it (a final dump is made first), create it again with the same name, then restore. Its password changes, so update the project's `.env`. Client commands inside the dump (shell, files, switching servers) are never run. Grants for other users in the dump are skipped: create the extra users again under **Access**.
- **Access**: view credentials (requires re-verification), change the project user's password (random, or one of your choosing), and manage additional database users (see below).
- **Delete**: deletes the database and its user; a final dump is made first. You must retype the name.

## Additional database users
In the **Access** dialog, under *Database users*, you can create users other than the project user, for example for a read-only report or a second app.
- **Privileges** per database: *Read-only* (SELECT), *Read-write* (SELECT, INSERT, UPDATE, DELETE), or *Full* (including changing structure). There are no global privileges.
- **Host** is only `127.0.0.1` and `localhost`; no user can connect from another machine.
- The password is **random** (shown once) or **your own** (12-100 characters from letters, digits, and `. _ + = : , @ % ^ -`).
- Changing the password, changing privileges, and deleting require re-verification; deleting also asks you to type the user name. Only users created from the panel can be changed or deleted here; other accounts are not touched.
- Deleting a database also deletes its additional users.
- Not available via API token (the list can only be read).

## Database server root passwords
The *Database server root passwords* card changes the administrator account of MariaDB, MySQL (`root`), and PostgreSQL (`dev`).
- Choose random or your own, then type the engine name to confirm (requires re-verification).
- The panel checks that the old password still matches, changes it, saves it to the secrets file owned by the machine owner, then verifies login with the new password. If verification fails, the file is restored.
- Update the connection in clients that use the root account (e.g. DBeaver). Projects use their own user and are not affected.
- Not available via API token.

## Slow queries
The **Slow queries** card on the Databases page shows which queries take the most time, and in which database. Only admins can see it. The button at the top of the page goes straight there.

Queries that are the same are joined into one row: total time, number of runs, average, longest, rows read, and when it was last seen. Only queries that once ran for more than half a second are in the list. Numbers and texts inside a query are replaced by `?`, because they can hold customer data. When the panel is not certain that every value is masked, the whole text is hidden.

The panel changes no database setting until you press the button:

| Engine | Turning on the recording | Good to know |
|---|---|---|
| MariaDB | Without a restart | The record is a file on this Mac that holds the real values of the queries. Only the account that runs the panel can read it. Above 5 MB the record is archived and the list starts again; the last five archives are kept |
| MySQL | On from the start | MySQL keeps the shape of a query without its values, and needs no log file for it. This recording is a part of MySQL and always on, so there is no button to turn it off. The list is empty again every time MySQL restarts |
| PostgreSQL | Needs one restart | The dialog names the sites that lose their connection. If PostgreSQL does not come back up, the old settings are put back. PostgreSQL does not record the rows read or when a query last ran, so the panel shows the amount of data |

For MariaDB that limit of half a second is `long_query_time` in **Server settings**, and you can change it there, to 0.1 seconds at least.

The mark **May need an index** appears when a query reads far more than it returns. An index on the columns after `WHERE` or `JOIN` usually helps. The panel never runs that query again and never creates an index; try it on a copy of the database first.

**Empty the list** deletes the record after you type the name of the engine, for example to measure again after a fix. The databases and their data do not change.

When the list cannot be read, the card says why:

- **The password was refused**: the administrator password may have been changed outside the panel. Enter the current password on that card (`root` for MariaDB and MySQL, `dev` for PostgreSQL) and press **Try and save**. The panel tries it on the server first and only saves it when it is accepted. The password on the server does not change. After five wrong attempts the field for that engine is closed for 15 minutes.
- **The panel has no password for it**: the engine was not installed through the panel, or the record is gone. If you have a backup with secrets, restore the file `db.env` from it.
- **The panel's account may not read the queries**: the password is right, but the account has too few privileges. For PostgreSQL, press **Give permission**: the panel's account becomes an administrator of PostgreSQL, as in a new installation of MacPanel. PostgreSQL does not restart. For MariaDB and MySQL, give the root account its full privileges back.

From Terminal: `macpanel db slow mariadb` (also `mysql`, `pgsql`), followed by `on`, `off`, or `clear`. For a refused password: `macpanel db login mariadb`.

## Server settings
The **Server settings** section changes key values for MariaDB and MySQL (`max_connections`, `innodb_buffer_pool_size`, `max_allowed_packet`, `long_query_time`) and Redis (`maxmemory`, eviction policy, AOF, save). The values are stored in a panel-specific file, the server restarts briefly, and if it fails to come up, the change is rolled back automatically. If you have stopped that server, the values are saved and take effect when it starts.

**Write slow queries to a file** is the switch `slow_query_log` of MySQL, for other tools that read that log. The Slow queries card does not need it.

- The file holds real data of the people who use your sites, such as names and email addresses. Turn it on only while you need it. Only your macOS account can read it, and the panel never shows what is in it.
- If you have not chosen a time limit, the field is filled with 0.5 seconds when you turn the switch on. A limit that is too low makes the file grow fast.
- Above 5 MB the file is archived, once a day; the last five archives are kept.
- Turning the switch off does not delete the file. **Delete log file**, below that switch, deletes what is in it and its archives after you type `mysql`. The size is next to the button, which only shows while there is something in the file. If the switch is still on, MySQL writes again from the start of the file.
- From Terminal: `macpanel db slow mysql clear-log --yes`. Only the log written through this switch is deleted. A log in another place that you chose yourself in `my.cnf` is not touched.

For MariaDB this section only shows whether the recording is on. Its button is on the Slow queries card.

## Adminer
If Adminer is installed, `https://db.lab` provides a web interface for MariaDB, MySQL, and PostgreSQL. The MacPanel installer does not install it; pgAdmin and phpMyAdmin in the Docker app catalog are alternatives. Choose the matching system and fill in the server and port:
| System | Server |
|---|---|
| MySQL / MariaDB | `127.0.0.1:3306` (MariaDB) or `127.0.0.1:3307` (MySQL) |
| PostgreSQL | `127.0.0.1:5432` |

Use the project credentials from the Databases menu. The server administrator account password is in the secrets file owned by the machine owner and is not shared through the panel.

## Redis
The Redis browser on the Databases page lets you search and view keys, and delete them (admin only).

Redis only listens on loopback, but other processes on the same machine can still use it if there is no password. To require a password, run this in Terminal:

```
macpanel redis password status     # current state (does not show the password)
macpanel redis password enable     # create a random password, set it in redis.conf, restart Redis
macpanel redis password disable    # restore the original state
```

- The password is stored in `~/.config/macminiops/redis.env` (permissions 0600). View and copy it yourself from that file for apps or clients such as DBeaver; do not send it in chat.
- `macpanel redis` and the browser in the panel use it automatically; the password never appears in process arguments.
- Your apps that use Redis must be given that password (in Laravel: `REDIS_PASSWORD` in `.env`). Apps that do not use Redis (`array` cache, `sync` queue, `file` session) are not affected.
- `enable` makes a timestamped backup of `redis.conf` and verifies that a connection without a password is rejected; if that fails, the configuration is restored automatically. Redis must be running, also for `disable`. If `redis.conf` already contains a `requirepass` that you set yourself, the command stops without changing anything.

## Other clients
Apps such as DBeaver can connect directly to `127.0.0.1` on the ports above. From another computer, use an SSH tunnel to this Mac.

# Runtimes

## PHP
Several PHP versions (8.2 and newer) can be installed side by side. Each site chooses its own version, and each version has its own PHP-FPM pool. New series appear under **Updates**, New versions tab, once Homebrew has them.

### PHP version for web and terminal
- **Web**: set per site (the FPM socket in its configuration). A summary appears on the **Default PHP version** card.
- **Terminal (CLI)**: the `php` command picks a version through a shim, in this order: a `.php-version` file in that folder or above it, then the MacPanel site whose folder contains that folder (so it matches the web), then the **global default** set on that card.
- Several versions stay installed side by side; only the `php` command picks one. Commands with a number, such as `php8.4`, always use that version.
- Enable it once in Terminal: `macpanel php shims` (adds one PATH block to `~/.zshrc` with a backup; undo with `macpanel php shims --remove`). Then open a new terminal. Check with `macpanel php which`.
- Only interactive zsh terminals use the shim. Workers and cron jobs use the version you choose in their form; choose the same version as the site. Without a choice they use Homebrew's default `php`, as non-interactive scripts do.

### Managing one PHP version
In the **Runtimes** menu, install or remove PHP versions. A version still used by a site (paused and Apache sites included), a worker, or a cron job cannot be removed. Press **Manage** on a version to configure it:
- **Extensions**: toggles for PECL extensions (redis, apcu, xdebug, imagick, and others). Extensions bundled with Homebrew PHP are already compiled in and cannot be turned off.
- **Settings**: common values such as `memory_limit`, `upload_max_filesize`, `max_execution_time`, and the FPM pool (process mode and `pm.max_children`, with a consistency check). They apply to websites, not to the terminal. If you stopped PHP-FPM for that version, its settings and extensions are still saved and apply once you start it.
- **FPM and log**: restart FPM for that version and read its log.

Terminal limits (e.g. `memory_limit` for a large test suite) are set with an `.ini` file in `/opt/homebrew/etc/php/<version>/conf.d/`, for example `zz-lab-memory.ini`. FPM pool values still override it for websites.

**Composer** is installed and updated from the same page. Per-project composer commands are in the site's Deploy tab.

## Runtimes
Node, pnpm, Go, and Python are managed by `mise`. This menu shows the installed versions and lets you install other versions or change the default. A version used by a project cannot be removed. Installation runs in the background; progress appears in the bottom-right corner.

If `mise` is missing, this page shows one card with an **Install mise** button (from Terminal: `macpanel setup mise`). Once it is installed, a card for each runtime takes its place.

## Workers and cron
The **Workers and cron** menu replaces Supervisor and crontab, and runs on top of launchd.
- **Worker**: always-on processes that are restarted automatically (Laravel queues, bots, and the like). Set the working folder, command, PHP version, and number of processes.
- **Cron**: scheduled tasks: every N minutes or hours, daily, weekly, monthly, when the Mac starts (after login), or a 5-field cron expression.
- **Type**: PHP, Node, and Python (one command), Shell (a zsh script of several lines), or Visit URL. Shell scripts run unrestricted as your account, so only paste scripts you understand.
- **Edit** (the pencil) opens what the task has now: command or script, folder, PHP version, number of processes, and schedule. Only what you change is replaced; its environment variables stay. A worker is restarted after you save. If the new version cannot be loaded, the old one is put back. The name cannot be changed. Only admins can open a task, because its script can hold a password.
- **Pause** stops a task, and it stays off after the Mac restarts too, until you press **Turn on**. Tasks restored from a backup are also saved turned off.
- A cron job that failed, and a worker that keeps stopping, appear under the **Alerts** bell and are sent to your phone when notifications are set up (see the chapter Monitoring).
- The log for each worker and cron job can be viewed from the same page (the **Log** button). The viewer is the same everywhere in the panel: filter by word, the last 100 or 500 lines, **Follow** to reload every 3 seconds, copy, and download.
- **Last result** says **Succeeded** or **Failed** with the exit code. The **Last run failed** filter lists the cron jobs to check, and **Run now** runs a cron job outside its schedule.
- The **Type and command** column shows the task type (icon) and its short command, for example `php artisan schedule:run`; hover to see the full path.

### Suggestions for Laravel projects

The **Laravel projects** card below the list inspects your Laravel sites and gives suggestions. Nothing is created automatically.
- A project is recognized from an nginx site whose folder contains `artisan`. What is read: whether the code has scheduled tasks, the value of `QUEUE_CONNECTION` (only that value is read from `.env`), and whether any code dispatches jobs to a queue.
- A **Scheduler (cron)** is needed only if the code has scheduled tasks. The **Suggested** status means there are tasks but no `schedule:run` cron every minute yet; the primary button creates it.
- A **Queue worker** is needed only if `QUEUE_CONNECTION` is not `sync` and some code dispatches jobs. With `sync` or without jobs, the status is **Not needed**.
- For items marked **Not needed**, a subtle **Create manually** button is available if you still want to create one. **Exists** means a similar task is already registered.
- Each button opens a confirmation dialog showing the name, folder, command, and schedule; creating requires re-verification. Tasks run through launchd after you log in on the Mac.

# Backups

## What a backup contains
Every backup contains:

- the files of all sites (`wwwroot`);
- a dump of every MariaDB, MySQL, and PostgreSQL database. Engines that are not installed are skipped; an engine that is off is left out (see "Schedule and retention");
- a database dump from the PostgreSQL containers of Docker apps (names ending in `-postgres-N`), if Docker is running. If Docker is off and the data may have changed since the last backup that has it, the backup is marked **Partial** with the name of the app;
- personal configuration files (dotfiles) and SSH public keys;
- the extra folders you chose yourself (`folders.tar.gz`, see below);
- a copy of the panel database;
- `manifest.json`: Homebrew packages, runtimes, PHP extensions, services, sites, and workers;
- `config.tar.gz`: php.ini, PHP pools, my.cnf, dnsmasq, and LaunchAgents. Configuration files that appear to hold secrets are left out and named in the manifest;
- `SHA256SUMS`: a checklist for verifying integrity.

Deliberately not included: test copies from the Branches tab, SSH private keys, the Git deploy key, the TOTP encryption key, the certificate CA, Docker volumes, and the logs and temporary files of isolated sites. Restoring is described in the chapter Reinstalling MacPanel.

## Extra folders
MacPanel and `~/Developer` are always included. For another folder, for example `~/Documents/work`, open the **Contents and schedule** tab, the **Extra folders** card, and press **Add folder**. It is included from the next backup on.

- At most 20 folders, all inside your home folder. System folders, hidden folders and `Library` are refused because they can hold keys and passwords.
- The same rules as for sites: `node_modules` and build output are skipped, and `.env` files only go into the encrypted archive with the secrets.
- Every backup copies the whole folder again. The card says how large that is per backup, and at most how much for all backups that are kept, including the two made before an update.
- For `Documents`, `Desktop` and `Downloads`, macOS asks once on the screen of the Mac whether the panel may read them.
- A folder that was moved or renamed is marked **Not included**. The backup still runs and names it in the log.
- To take it back: **Browse** on its row in the list of backups, then choose **Extra folders**.
- From Terminal: `macpanel backup folders list`, `macpanel backup folders add ~/Documents/work`, `macpanel backup folders remove ~/Documents/work`.

## Automatic restore test
A matching checksum only means that the files did not change. The **Restore test** card on the **Status** tab proves more: a backup is restored for real into a temporary place on this Mac, its contents are counted, and all of it is thrown away.

- Every site is unpacked and its files are counted. Every dump is loaded into a new, separate database server, and its databases and tables are compared with what the dump holds. The panel database is opened and checked. Sites and databases in use are not touched.
- It runs by itself after a scheduled backup, every 7 days. You can change that to 14 or 30 days, or turn it off. **Test the latest backup** runs it now.
- What cannot be proven is said as it is: the archive with secrets needs your own `age` key, and dumps of Docker apps are only checked for damage.
- When a part fails, an important alert appears. The next backup is then tested right away.
- It needs temporary free space as large as the contents of the backup. When there is not enough, or the backup disk is disconnected halfway, the test stops and the card says why. That does not count as a failed backup.
- From Terminal: `macpanel restore drill`, and `macpanel restore drill --every 14` for the interval (0 = off).

## Encrypted secrets (optional, strongly recommended)
Site `.env` files, 9Router data, `db.env`, `redis.env`, per-project database credentials and proxy connections are **not** included in plain text. If you provide an `age` **public key**, they are all wrapped in a single `secrets.tar.gz.age` file that only the holder of the private key can open. Set it up on the Backups page, **Contents and schedule** tab, **Secrets in backups** card:

1. On another computer (not this Mac), install `age`, then run `age-keygen -o backup-key.txt`. Keep the contents of that file in a password manager or another safe place outside this Mac. That is the private key: do not send its contents to anyone, including in chat.
2. Copy the `Public key: age1...` line (the public key is safe to share), paste it into the card, and press **Save key**. A private key pasted by mistake is refused in the browser and never sent. A public key with missing or changed letters is refused too.
3. If the `age` program is not on this Mac yet, the card offers **Install age**. Until it is installed, secrets are left out of backups.
4. Press **Run a backup now**. The backups you already have still lack the secrets.

Once it is on:
- **Change key**: the backups you already have stay locked with the old key. Keep the old private key for as long as you keep those backups.
- **Turn off**: the next backup has no secrets. The backups you already have do not change.
- **Restoring**: the **Restore from backup** page takes the private key. From Terminal: `age -d -i backup-key.txt secrets.tar.gz.age | tar -xzf - -C ~`.
- Optional: also keep a copy of the private key in the Mac Keychain for quick restores, then read it with `security find-generic-password -s service-name -w | age -d -i - secrets.tar.gz.age | tar -xzf - -C ~`. The Keychain copy does not replace the offline copy: if the Mac dies, the Keychain goes with it.
- From Terminal: `macpanel backup dest set --age-recipient age1...` (an empty string turns it off) and `macpanel backup dest install-age`.

Without a public key, this step is skipped with a clear message in the log; no secrets are stored in plain text.

## Backup location (one location, selectable)
Backups are written to **one location** at a time. In the **Contents and schedule** tab, **Backup location** card, you choose between the internal disk and any external disk that is plugged in. The list is read from the system (not a fixed list) with each disk's format and free space, so a new disk shows up by itself.

- **The internal disk is not a real backup**: if the Mac fails or is lost, the backups go with it. The panel warns you when you pick it. Choose an external disk when you have one.
- **exFAT, FAT, and NTFS have no file permissions.** Backups contain database dumps, so anyone who plugs that disk into another computer can read them. The panel warns about these formats. APFS (preferably encrypted) is safer.
- An external disk keeps backups in `macmini-backup/<date-time>/`. The panel assembles a backup on the internal disk, copies it to the disk, **verifies the checksum**, and only then counts it as done.
- **The disk name is not the marker.** The `macmini-backup` folder is created when you choose the disk, and backups are only written if that folder is there. Another disk that happens to have the same name is never written to. If the disk was reformatted, choose the location again (the internal disk first, then that disk).
- **Disk unplugged**: its rows stay in the list labeled *Not found*, with Browse and select disabled. The overview shows a backup-location-not-found warning. If a scheduled backup is due while the disk is missing, it is **skipped with a warning** (not a silent failure) and runs by itself once the disk is plugged in, only if one is actually due. A manual `macpanel backup run` fails with a clear message.
- **Changing the location** does not move old backups: they stay where they are and stay in the list with their location. Select backups and use **Move to the location in use** to bring them over: each backup is copied, its checksum is verified, and only then the original is deleted (failed verification = the original stays).
- The same backup can be on two disks. Each copy has its own row, and is deleted or moved on its own.
- Retention (count and age) only applies to the location in use. Backups at an old location are not pruned automatically; delete them by hand if needed.
- Choosing a location **turns off the old offsite copy** (below): there is now one location.
- From Terminal: `macpanel backup loc list` (JSON), `macpanel backup loc set --loc internal` or `--loc "/Volumes/<disk>"`, `macpanel backup loc move --names <date-time> ...`. When that backup is on two disks, say which copy you mean: `--from` to move it, `--loc` for `macpanel backup delete`. For an old disk you no longer use, the **Remove from list** button (or `macpanel backup loc forget --loc "/Volumes/<disk>"`) drops it from the list without touching the disk; only for a disk that is unplugged and not the location in use.

## Old offsite copy (external disk)
This section applies if you have not chosen a location in the **Backup location** card. Choosing a location turns this offsite copy off. A copy on the same disk is not a real backup. Set a destination on an external disk:

- `macpanel backup dest set --dir "/Volumes/<disk name>/<folder>"` (the folder must already exist and be writable).
- Each backup is then copied to `macmini-backup/<date-time>/` on that disk, **verified with a checksum**, and the number of copies follows the local retention. `macpanel backup dest status` shows the latest result.
- The panel only declares the offsite copy safe if the latest copy passed verification, is less than 14 days old, and is still on the disk. If the disk is not plugged in or the copy fails, a **warning** appears in the panel; it never fails silently.

## Schedule and retention
- Automatic backups are run by launchd. In the **Contents and schedule** tab you can set the time, the **interval (1 to 30 days)**, the retention, and **turn automatic backup off** entirely if the disk feels full. While it is off, no new copies are made until it is turned on again or "Run now" is clicked; manual backups still work.
- A backup missed because the Mac was off is made up once, about five minutes after login.
- **Partial backup.** A database engine that is off or cannot be read does not cancel the backup. Sites and the other databases are still saved, and the backup is marked **Partial** with the names of what is missing. Start what is named there: a database engine in **Apps**, a Docker app in **Docker**. The alert clears after a complete backup. In Terminal the exit code is 3. If the site files cannot be saved, the whole backup fails.
- From Terminal: `macpanel backup config set --time 02:30 --keep 7 --every-days 2` (interval) and `--enabled no` (turn off). `macpanel backup run` always runs a backup even if the schedule is off.
- Retention is by number of archives and by age. The newest archive is never deleted, and neither is the last archive that still has a given database engine or the database of a Docker app. So while a database stays off, there can be more archives than the limit. As long as that engine or app is installed, that archive cannot be deleted by hand either until a newer backup has it.
- **Backups before an update.** Installing an update makes a backup first. In the list it is labeled **Before an update**. These are counted separately: the latest two are kept, so they do not push out scheduled and manual backups. The age limit still applies. They do not replace a scheduled backup either: the schedule runs at its usual time.
- The "last backup is old" warning follows the schedule: daily is 36 hours, every N days is N days plus 12 hours. When the only recent backup is one made before an update, the warning is "The scheduled backup is late".

## The Backups page
| Tab | Contents |
|---|---|
| Status | The latest backup, the restore test, and the list of backups |
| Contents and schedule | Location, extra folders, secrets, schedule, and retention |
| Clean up | Delete old backups, dumps, and extracted files |
| Git repositories | Commits that were not sent to a server |

- The **Latest backup** card says when the last backup was made and on which disk, its schedule, and whether `.env` files and passwords are included. Its state is **Readable**, **Overdue**, **Partial**, **Disk not connected**, or **Same disk as the data**.
- View the list of archives and their sizes.
- **Clean up**: delete by selection or automatically according to retention, with a preview before it runs. When the list has changed since the preview, nothing is deleted and you are asked to run the preview again. Only files matching the dump or extraction pattern are deleted.
- **Restore from backup**: for taking one site back (see below) or moving to a new Mac (the steps are in the chapter Reinstalling MacPanel). A disk that is not connected is named. **Check backup** only reads, so you can use it to test your backups.

### Git repositories: commits not sent
The **Git repositories** tab lists projects with commits, changes or stashes that exist only on this Mac. The panel looks in the site folders, `~/Developer` and the extra backup folders, a few times a day. It only reads git data on this Mac: it does not contact a server and sends nothing.

- Commits that wait longer than 7 days show up in **Alerts**. For a repository you leave alone on purpose, press **Do not remind**.
- **Only on this Mac** means the repository has no server address yet.
- Sending them stays up to you, with `git push` or from your editor.
- From Terminal: `macpanel repos scan`.

### Taking one site or database back
For a site that broke or data that was deleted, on the same Mac:

1. Open **Restore from backup**, pick a backup from before the damage, and press **Check backup**. You do not need the backup key.
2. Sites and databases that are already here say **Already on this Mac** and are not ticked. Tick only what you want to replace. To take the code and its data back to the same moment, tick both the site and its database.
3. Press **Show the plan**, read it, then **Restore**.

- **The current version is always kept first.** The site folder moves to `backup/replaced/`, the database is dumped to `backup/db/`. If anything fails halfway, all of it is put back.
- **What stays as it is now**: the `.env` file, the address and settings of the site, its PHP version, and the database user and password.
- **What is not included**: files and data added after that backup was made. They are still in the kept version.
- `node_modules` and build output are not in a backup. They are made again, or taken from the current version when the packages and build step is off.
- Workers and cron jobs of the site are paused meanwhile, then turned on again.
- A site that runs in Docker, and a database that was not created by the panel, cannot be replaced from here. Their row says why.

The **Kept versions** card on the same page puts the previous version back with **Put back**. The two versions trade places, so you can do it again. Delete a kept version once you no longer need it: a large site folder takes up disk space.

### Browsing an archive
**Browse** opens the contents of an archive. Files or folders you extract go to `backup/restore/` on the **Mac**, not on the computer you use to open the panel. The original files are not overwritten.

- The top of the window says which disk the archive is on, its full path (with a copy button), its size, and its file count.
- Each row shows a size and a modified date. A folder's size is the total of everything inside. Click the path above the list to go up.
- The first read of a large archive takes a few seconds because its contents are indexed. After that every folder opens instantly.
- Names with a semicolon, dollar sign, backtick, pipe, angle bracket, backslash, double quote, asterisk, or question mark are listed but cannot be extracted. Names with parentheses, square brackets, or `%` (for example a `(main)` or `[id]` folder) can.
- `._name` files (macOS metadata) are hidden from the list, but are still included when their parent folder is extracted.

## Important
When the backup location is the internal disk, backups are stored on the same disk as the data. That protects against accidental deletion, but **not** against disk failure or loss of the device. Choose an external disk in the **Backup location** card, and leave the **Restore test** on. Restoring onto another Mac is still something to try yourself.

# Apps and services

The **Apps** menu checks each service directly against its port or socket, not from records, so the status reflects the actual state.

## Core services
nginx, PHP-FPM (each version), MariaDB, MySQL, PostgreSQL, Redis, and dnsmasq (DNS for `.lab` domains). Start, stop, restart, and view-log buttons are available. MariaDB, MySQL, PostgreSQL and Redis have an **Install** button when they are missing (see the Databases chapter).

**Stop** means the service stays off, even after the Mac restarts, until you press **Start**. Saving settings and updating packages do not turn on a service you stopped. A service that you stopped shows as **Turned off** and raises no alert; a core service that goes down by itself still does, on your phone too. Docker has its own **Start automatically** switch.

The panel itself cannot be stopped from the panel, and dnsmasq (which runs as root) is display-only; its settings are under **System > DNS**.

## Apps you install yourself
The panel supports these three apps, but the MacPanel installer does not install them. Once present, Uptime Kuma and Netdata can be started and stopped from this page.
| App | Address | Purpose |
|---|---|---|
| Adminer | `db.lab` | Web interface for databases |
| Uptime Kuma | `kuma.lab` | Uptime monitor; also available in the Docker app catalog |
| Netdata | - | Fallback source for temperatures. Its Homebrew package has no dashboard; charts are on the Monitor page |

## Optional apps
The **Install** button installs the app. Those with a web page are opened through nginx at `<name>.lab`:
| App | Purpose |
|---|---|
| Mailpit | Catches test emails (SMTP `127.0.0.1:1025`) |
| Memcached | In-memory cache |
| 9Router | AI model router and proxy |
| Apache | Web server for sites that need `.htaccess` (see below) |
| Cloudflare Tunnel | Public access per site (see below) |
| Docker (Colima) | Containers and the app catalog (see the Docker chapter) |

9Router note: the dashboard uses a default password set by its author. 9Router refuses remote logins until that password is changed, so change it first from the machine itself at `http://127.0.0.1:20128` (from another computer: `ssh -L 20128:127.0.0.1:20128 <machine>`, then open `http://localhost:20128`). Account data is stored in `~/.9router` and is included in backups only when you have set an `age` key (see the Backups chapter).

### Apache for sites that need .htaccess
Install **Apache** from the Web server tab, then start it. Apache listens only on `127.0.0.1:8080` and cannot be reached from the network; nginx still handles HTTPS and the private-network restriction. Once it is running, tick **Serve with Apache** when adding a PHP or static site (**Websites > Add site**). That site appears with the Apache type and its own filter tab.

Limits: Apache sites use one vhost per site (`.htaccess` is honored, directory listing is disabled). Advanced per-site settings (rewrite rules, aliases) are not yet available from the panel for this type, and WordPress is still served by nginx. Terminal commands: `macpanel app install httpd`, `macpanel service start httpd`, `macpanel site add <name> <folder> --apache`.

## Cloudflare Tunnel (optional)
`cloudflared` is installed from Homebrew through the Apps page. Nothing is open after that: public access is turned on per site in the **Public** tab, with a temporary address or a permanent address on your own domain (see the Websites chapter). The "Running" status means at least one tunnel is active. **Stop** closes all public access at once, including permanent addresses and the GitHub webhook, so each site has to be opened again afterwards. Removing the app also closes everything.

## MacPanel in the menu bar
A small icon at the top right of the Mac's screen, without opening a browser. It only appears on the Mac where MacPanel is installed, not on a phone or another computer that opens the panel.

A new installation brings it, except with `./install.sh --no-menubar`. If you already had MacPanel, the Overview page offers it once. After that, the **Install** and **Remove** buttons are at the bottom of the **Apps** page, for admins. The app is in `~/Applications/MacPanel.app` and is updated together with MacPanel.

| Next to the icon | Meaning |
|---|---|
| Nothing | Everything is running normally |
| A number | How many things need attention |
| `?` | The status is not known yet |
| `!` | MacPanel is not responding |

- **In the menu**: alerts, your sites and their status, MacPanel updates, memory, disk, and the last backup. Click a row to open its page in the panel, or the site.
- **What it cannot do**: start or stop services and sites. Open the panel for that.
- **Restart MacPanel** only appears when the panel did not respond to several checks in a row. Sites and databases are not restarted.
- **Notifications on this Mac** are off until you turn them on; macOS then asks for permission. You get one message when a problem appears and one when it is over. If you refused the permission before, turn it on in System Settings > Notifications > MacPanel.
- **Notifications do not appear on the screen** while the Mac's screen is shared or viewed from another computer, for example with Screen Sharing. That is how macOS is set by default. The messages are still in Notification Center: click the clock at the top right of the screen. To change it, open System Settings > Notifications and allow notifications *when mirroring or sharing the display*. Whoever sees your screen then sees the messages too.
- **Open at login** can be turned off in the menu. To open it yourself, open MacPanel from the Applications folder in your home folder.
- **Language** follows macOS, or choose Indonesia or English.

In Terminal: `macpanel app install menubar` and `macpanel app remove menubar`. Removing takes away the app, opening at login, and its settings.

When MacPanel is built from source, this app is built on your Mac as well, with the Command Line Tools. If that fails, the panel keeps running and the message says why.

## Removing optional apps
Removal requires re-verification and typing the app name. The app's user data is not deleted. Removing Docker also leaves its containers, images, and volumes in place, and they are used again if Docker is reinstalled; the removal result names the folder.

## Large downloads that often get interrupted

If your network often interrupts large downloads (symptom: npm/pnpm installs fail with `ECONNRESET`, for example when installing a Next.js project), turn on the local proxy that resumes downloads from the point of interruption:

```
macpanel proxy enable     # turn on (LaunchAgent, 127.0.0.1:4873 only)
macpanel proxy status     # state and cache contents
macpanel proxy disable    # turn off; cache is kept
macpanel proxy purge      # delete the cache
```

- It is used only by project installs started from the panel/`macpanel` (Next.js and similar) while the proxy is active and healthy; if the proxy is off, installs go straight to the registry as usual.
- It is not a general-purpose proxy: GET only, npm package paths only, official npm registry only. Files are checked against the registry's SHA-512 integrity value before they are considered complete.
- An interrupted download keeps going in the background; the next attempt uses the result immediately. The cache is stored in `~/.cache/macpanel/regproxy` (old files are pruned automatically).
- Projects outside `macpanel` (where you run `npm install` yourself) can use it with `npm_config_registry=http://127.0.0.1:4873/`.

## The `.lab` domain
dnsmasq answers every `*.lab` name with this Mac's private-network address, and nginx serves HTTPS using a local certificate (mkcert). Client devices need to trust that local CA and use this Mac as DNS for `.lab` domains (in Tailscale: Split DNS). The steps for iPhone and iPad are in the Websites chapter; the DNS check is under **System > DNS**.

# Monitoring and system

## Overview and Monitor
The panel records one sample every 30 seconds and keeps it for 7 days. Charts contain only real measurements; if a value fails to be read, the point is empty (not 0). The Overview headline answers whether the server is healthy. When there is an important problem (a service or site is down, a disk is almost full) it says how many, and **View** opens the Alerts bell. Smaller alerts are only in the bell.

- **CPU**: total usage, 1, 5, and 15 minute load averages with a state (Light below half the core count, Busy, or Full above the core count), and the three busiest processes right now. Process percentages are per core like Activity Monitor, so they can exceed 100%.
- **Memory**: App Memory + Wired + Compressed, the same definition as macOS Activity Monitor (memory used by cache is not counted as used). Below the percentage a breakdown bar shows Apps, Wired (system), Compressed, and File cache (hatched, can be released at any time), plus Swap and Memory pressure (Normal, Getting heavy, Critical), and the three processes using the most memory (RSS: physical memory the process holds right now; it can differ slightly from the Memory column in Activity Monitor, and apps like Chrome show per process, not combined). Swap "Not in use" means macOS has not created any swap file yet, which is healthy. Values that cannot be read are hidden, never shown as 0.
- **Disk**: the data volume. Sizes use base 1000 (GB) like macOS System Settings; memory uses base 1024 like About This Mac. The card also shows "purgeable" space that macOS can free by itself; System Settings adds it to the "available" figure, whereas the "free" figure in the panel is space that is genuinely empty.
- **Load**: load average.
- **Bandwidth**: the byte difference per network interface; the period total is the sum of the differences, so restarting the Mac does not lower the figure. The Network card in Overview also shows total in and out over the last hour, peak incoming rate, and an incoming rate chart; these come from physical interfaces only, because Tailscale traffic also passes through them and would be counted twice.

## Hardware
The **Machine health** card in Overview and the **Hardware** section in Monitor show CPU, GPU, and SSD temperature, fan speed, system power, memory pressure, SSD health, and the disk-full forecast. One sample every 30 seconds, kept for 7 days.

- **Sources.** `macmon` (Apple Silicon, no sudo) is the primary source for CPU/GPU temperature, fans, power, and memory pressure. SSD temperature is read from SMART through `smartmontools` (no sudo). Memory and ambient temperatures are available only when Netdata is installed. If macmon is absent, temperatures are taken from Netdata and the screen notes that the scale is different. With neither, the screen says "no temperature source" and shows no figures. Install macmon with `brew install macmon`.
- **Power** is read only from macmon: system power, then CPU, GPU, Neural Engine, and RAM from the chip sensors. **Other** is the rest of system power with no sensor of its own (SSD, USB disks, Wi-Fi, fan, power supply loss). When the machine is idle, Other is the largest part. Per-component history starts when MacPanel 0.2.0 is installed.
- **Impossible values** (temperatures outside 5 to 125 degrees, negative fan speed, and the like) are discarded, not replaced with another figure.
- **Memory pressure** is more meaningful than the percentage of memory used: high pressure means macOS is forced to compress or swap memory contents to disk.
- **SSD health** is only the SMART status (Healthy or Problem). The wear percentage is not available without sudo, so it is not shown.
- **Estimated disk full** uses a linear trend and only appears once there is at least 24 hours of data. If usage fluctuates irregularly, the forecast is marked "rough" and does not trigger a warning.
- **Stale data.** If the latest sample is older than 2 minutes, the screen marks it stale and does not show old figures as the current condition.

### Load, disk activity, and extra sensors

- **CPU core and GPU load.** This chart separates performance cores, efficiency cores, and the GPU, so you can see which part heats the machine (for example the GPU during a game).
- **Disk activity.** Combined read and write rate of all disks, internal and extra. It is sampled for a moment every 30 seconds, so short bursts in between can be missed.
- **Memory and air-inside-case temperature** are drawn in the temperature chart when their sensor provides data. Air inside case is measured inside the machine, not room temperature.

### Extra disks

The **Extra disks** card in Monitor lists every extra disk the system can read (USB, Thunderbolt, network), with no hard-coded names.

- **History.** Usage of each disk is recorded every 5 minutes and kept for 7 days. Under the usage bar there is a small line on a 0 to 100% scale and a note saying whether usage went up or down in the selected range. A newly connected disk appears at once; its history follows after two records.
- **Unplugged disks** stay visible with a "Not connected" mark and the time they were last seen, until their history runs out.
- **Alerts.** An extra disk is flagged at 90% full (important at 95%). A disk that disappears is flagged for 1 hour and then clears itself, because the panel cannot tell a disk you unplugged on purpose from one that dropped out. A SMART "failing" status on any disk is an important alert.
- **Temperature and health of USB disks.** Most USB disks do not pass SMART to macOS, so their temperature and health cannot be read. The panel says so plainly ("this disk does not report") and does not guess.

## Analytics
The menu **Analytics** shows the visits to all sites at once; the tab **Traffic** of a site shows the same for that site. The period is today, 7 days, 30 days, 3 months or 1 year. Everything is counted from the nginx log on this Mac: no script is added to your sites and nothing is sent to another service.

- **Page views** are pages that were really shown. **Other requests** are pictures, scripts, app data and bots.
- **Visitors** are counted by distinct IP. Several people on one network can count as one, and one person who changes networks can count as two.
- The **country** is only known for visitors through public access, because Cloudflare names it.
- **Browser, system, device and bot** are read from the name that the browser sends, which can be faked.
- The **comparison** with the period before uses the same hours, and appears only when that period was recorded.
- Every site is recorded, also one whose WAF rules are **Off**. Paused sites and MacPanel itself are not.

### How long logs are kept, and deleting them
The card **Storage of the visit logs** at the bottom of the Analytics page sets how long records are kept:

| Record | Default | Choices |
|---|---|---|
| IP addresses, pages, WAF events and the protection history | 30 days | 7, 30, 90 or 365 days |
| nginx access logs, which hold the full address of every request | 7 days | 7, 14 or 30 days |
| Findings in form contents: IP, page and field name, without the contents | as the nginx access logs | as the nginx access logs |
| Numbers without IPs and pages, for the long-term charts | 13 months | fixed |

A shorter time deletes what is older at once. **Delete logs** deletes the records of one site or of all sites: statistics, WAF events and history, the findings in its form contents, and its nginx log lines, rotated copies included. This cannot be undone, is for admins only, and is recorded under Activity. WAF settings and the block list stay. Copies in older backups stay too.

## Connectivity
The **Connectivity** section in Monitor (and two rows in the Machine health card) measures once per minute and keeps the data for 7 days:

- **Tailscale**: the status (Connected, Stopped, Login required), whether this Mac is online on Tailscale, and the number of other devices online. Stopped or offline means remote access to this Mac is cut off.
- **Internet**: the round trip of one small HTTPS request to two public servers (`1.1.1.1` and `8.8.8.8`). The internet is considered down only if both fail.
- **DNS**: whether a local name (the panel domain) and one public name can be resolved.
- The availability percentage is calculated from the samples that exist, not from time: if the panel itself is down, that is not counted as the internet being down. A measurement that failed to run is never recorded as "down".

## The Alerts bell

The **Alerts** bell in the top bar lists problems happening now; each alert goes away by itself once its problem is resolved.

- **Mark as read** takes the alert out of the list and out of the Overview, for your account only. It moves to **Already read** below the list until the problem is solved, and shows as new again if it gets worse or returns after 10 minutes.
- Important problems you have read are still mentioned in one line on the Overview until they are solved. Services that are down still count in the headline as well.
- **History** records when alerts appeared and were resolved, for 30 days. Click one that is still active to open its page. An admin can **Clear history**; active alerts are not deleted.
- How often one site was down, up to 90 days back, is in the **Uptime** card on the page of that site (see the Website chapter).
- Closing a disk image or releasing a disk from the panel raises no alert.

### What raises an alert

| Group | An alert appears when |
|---|---|
| Disk | The internal disk is 85% full (important at 92%), an extra disk is 90% full (important at 95%), the internal disk is forecast to fill within 14 days (important: 3 days), a SMART status is bad, or an extra disk disappears |
| Memory | 95% of memory is used, memory pressure reaches 80% (important at 90%), swap is above 2 GB, or more than 1 GB of swap is left over while over 50% of RAM is free for 30 minutes |
| Temperature | CPU or GPU reach 85 °C (important at 95 °C), the SSD reaches 70 °C (important at 80 °C), or macOS throttles CPU speed |
| Services and sites | A service is down, a site does not answer or answers with an error, a site is waiting for Docker, or a certificate expires in less than 14 days |
| Test copies | A copy could not be updated or its job stopped halfway, or it was not opened and got no push for 14 days |
| Workers and cron | The last run of a cron job failed (for one that runs more than once an hour: two failures in a row), a worker keeps stopping (seen in three of the last six minutes), or macOS has not loaded it. Paused ones are not checked |
| Backup | There is no backup yet, the last backup is old, the scheduled backup is late, the last backup is only partial (a database is missing from it), the backup disk is not plugged in while the next backup is a day away or already missed, the offsite copy has a problem, or a backup failed its restore test (important) |
| Git repositories | Commits have been on this Mac only for more than 7 days |
| Connectivity | Tailscale is stopped or offline for 2 minutes (important), the internet is down for 3 minutes, the internet is slow (average above 300 ms), or `.lab` names go unanswered for 2 minutes |
| Sign-in | Five failed attempts within 15 minutes, blocked sign-ins (important), or a sign-in from a new device |
| Home network | A service is open to the home network; see "Services exposed to the home network" below |
| Proxy | The guard turned the proxy off, strict mode is holding traffic, or the All apps coverage stopped |
| Public access | A site that is open without a time limit got a new address; shown for a day |
| Isolation | An isolated site is not running (important), or its trial is over |
| WAF | An address was blocked automatically in the last 24 hours, 20 addresses or more were blocked within 10 minutes (important), automatic blocks could not be put in place for more than 10 minutes, the check of form contents stopped and could not be started again (important when a site uses Block), emergency mode is on, **Under attack** is on for more than 24 hours without a time limit, its check page does not work (important), or **Known bad addresses** could not be updated for more than 2 days |
| MacPanel | There is a new version of MacPanel |
| Automatic updates | A tool failed to update, or the last run did not finish |
| Package security | A project package that goes to the server has a critical security hole |
| Support dates | A version of PHP, a runtime or a database that is in use gets no more security fixes, or only for another 30 days |

The temperature, memory pressure, and swap limits can be changed; see "Setting alert thresholds" below.

When the panel fails to read something, the last known alerts are kept instead of being treated as resolved. "Service status cannot be read" appears after 2 minutes and "Disk list cannot be read" after 15 minutes. The second one usually means an external disk hangs; check that disk. Monitoring that has stopped (hardware, connectivity, service exposure) is reported too.

## Phone notifications
In **Settings > Notifications**, on the **Phone notifications** card, important alerts can be sent to your phone through [ntfy](https://ntfy.sh) (a free app for Android and iOS), including a "recovered" message when the problem is resolved.

1. Click **Generate random topic**, then **Save**. Copy the topic that appears (shown only once) and subscribe to that topic in the ntfy app on your phone.
2. Click **Send test message** to confirm it reaches your phone, then **Enable**.
3. Choose the level: important only, or important and attention.
4. Choose the **Message language**: Bahasa Indonesia or English. It can differ from the panel language.

Good to know:
- **The topic works like a password.** On the public ntfy.sh, anyone who knows the topic can read its messages. The panel stores it encrypted. It is never shown again, written to the audit log, or sent through the API.
- **Messages pass through the ntfy server** you chose. The content is only the alert title and details, with no passwords or file paths. For full control, run ntfy yourself and fill in its address (must be https, not an internal address).
- **The first enable is silent**: alerts that already exist when notifications are first enabled are not sent, only new ones. The test message answers "does the path work".
- **Not noisy**: an alert must be visible for two consecutive minutes before it is sent, is not resent while it is still active (except important ones, which are reminded every 6 hours), and at most 12 messages are sent per hour.
- **Automatic blocks**: the first one is sent at once, after that at most one summary per hour. The message holds no IP address or page.
- Only an admin through a human session with password re-verification can change it. An API token never can.

### Telegram
The **Telegram** card in Settings sends the same alerts through a Telegram bot of your own, to a private chat or to the group of your team. Use it next to ntfy or instead of it.

1. In Telegram, open **@BotFather**, send `/newbot`, then paste the token you get into the Telegram card.
2. Open the bot and press **Start**, or add the bot to the group of your team.
3. Click **Find chats**, choose one, send a test message, then **Enable**.

The token is stored encrypted and is not shown again. The level and language of the messages follow the Phone notifications card. Use a bot of its own for the panel: a bot that another program already uses cannot look for chats.

### Weekly summary
The **Weekly summary** card in Settings sends one message a week through ntfy and Telegram, whichever is on: the number of alerts, the age of the last backup and the result of the restore test, sites that had problems, the number of site outages and the longest one (only when there were any), free disk space, waiting updates, packages with critical security holes, versions that are no longer supported, sites that are open to the internet without a time limit, and repositories with commits that have waited too long. It also arrives when all is well, so a message that does not come is a reason to check on the Mac.

- It is off by default. Pick the day and the hour, then turn it on.
- **Preview** shows the message as it is now without sending it. **Send now** sends it outside the schedule.
- If the Mac was off at that hour, the summary is sent once, after the Mac is back on.
- What the panel cannot read is left out. The message holds only numbers and names of sites, folders or disks, with no file paths or passwords.

## Setting alert thresholds

In **Settings > Notifications** there is a card "Temperature and memory alert thresholds". It holds the "attention" and "important" limits for CPU/GPU temperature, SSD temperature, memory pressure, and the swap limit. The default values are only reasoned guesses, so it is best to adjust them after you have looked at the charts in Monitor for a few days: set the limit slightly above your machine's normal peak so that the alerts that appear are meaningful.

- Changes are used immediately by the bell in the top bar and by phone notifications, without restarting the panel.
- The "attention" limit must be lower than the "important" limit. Values outside a sensible range (for example a temperature below 40 °C, which would make the alert fire constantly) are rejected with a clear message.
- A decimal comma may be used (72,5).
- The "Restore defaults" button resets everything.
- Only an admin can change them. Read-only users and API tokens can only view. Every change is recorded in Activity.

## Services exposed to the home network

The **Open to your home network** card in **System > Firewall & ports** (Monitor shows a summary) answers one question: is there a service on this Mac that other devices on the home network can reach when it should only be local? Development services (database, cache, mail catcher) should only listen on `127.0.0.1`; use Tailscale for remote access.

- Every 5 minutes the panel lists the services listening outside loopback, then tries to connect to this Mac's home network address, from this Mac itself. A service is considered open if that connection succeeds and no rule blocks it. This does not prove that another device can get in; the final proof is trying it from another device on the same Wi-Fi. A port whose block rule is in effect is shown as "Blocked".
- An alert appears when the same service is seen as open 2 times in a row (about 10 minutes), so that a service that has just come up does not immediately trigger an alarm. The alert is also sent to phone notifications if those are turned on. Ports that hold data (database, Redis, Memcached) are rated "important", the others "attention".
- Built-in macOS services (AirPlay, Continuity, and the like) are marked "Part of macOS" and do not trigger alerts.
- **SSH (port 22)** is listed too. No rule blocks it from the home network, and that is intentional; what protects it is login with a key. The **SSH login** card in the same tab shows whether passwords, root, and interactive codes are refused.
- **Marked as intended**: services that are intentionally open (for example nginx, which answers but rejects devices outside your Tailscale) are recorded by process name and port. **Mark as intended** adds one, **Remove mark** deletes it. This only changes the alert; it does not close the port; to close it, press **Block** on its row or bind the service to 127.0.0.1. Only an admin can change it, and every change is recorded in Activity.
- **Limits to be aware of**: process names are only visible for services owned by this user. System-owned services (for example SSH and Screen Sharing) are found from connections to ports 1 through 1024 plus a few important ports, and their names are guessed from the port number. System-owned ports above 1024 are not found. This check sends short connections to those ports every 5 minutes, which may be recorded in the related services' logs.
- From Terminal: `macpanel sys exposure` shows the raw result (JSON).
- **Blocking a port from the home network**: press **Block** on the service's row and approve. The row changes to "Blocked" once the rule is in effect. For another port, or to block Tailscale devices too, use **Add rule** in the **Blocked ports** card. **Remove rule** opens it again.
- **Firewall helper**: the panel does not hold root privileges, so it uses a small helper that is installed once. Install it from that card with the Mac login password (used once, not stored or recorded) or with `macpanel firewall install` in Terminal. While the helper is missing or the packet filter (pf) is off, **Block** is disabled and the reason is written under the table. **Remove helper and all rules** removes it without the Mac password.
- **Rule status**: "In effect" means the helper read the rule from the running firewall; "Not in effect" means the rule is written but the port is open (run `macpanel firewall install` to put it back); "Not verified" means the helper isn't answering. The final proof is still to test from another device on the same Wi-Fi.

## System page
| Tab | Contents |
|---|---|
| Firewall & ports | Services open to the home network, blocked ports, and who can log in over SSH |
| Processes | All your processes, sorted by CPU or memory, with search; development processes can be stopped |
| Disk space | Free space, usage per folder, and cleanup |
| Memory | Whether there is enough, the biggest users, services you can stop, and swap |
| Packages | Every Homebrew package (formulas and Mac apps): version, updates, used by; remove tools you no longer need |
| DNS | Whether `.lab` sites resolve on this Mac and on Tailscale devices, with the steps to fix it (read-only), then encrypted DNS for internet sites |
| Tailscale | Whether the Mac can be reached from outside your home, connected devices, and Terminal commands if there is a problem |
| Proxy | Internet access through a proxy (see the Proxy chapter) |

Docker has its own page, and how to uninstall MacPanel is in **Settings > About**.

Firewall changes are made through the helper installed once (see above). Changing macOS Sharing needs `sudo` and is not done from this page; the panel only shows the commands.

The page address follows the open tab (for example `#/sistem/dns`), so reload, the Back button and links to a tab work.

### The DNS tab
The first card, **.lab addresses**, checks two paths separately, because either one can break on its own:

- **On this Mac**: the local resolver (port 5354) answers `.lab` names with `127.0.0.1`, so they work without internet or Tailscale. Without the local resolver, the tab checks the server macOS actually uses.
- **On Tailscale devices**: phones and laptops get this Mac's Tailscale address from dnsmasq. The tab checks the dnsmasq answer and the Tailscale split DNS setting. Without Tailscale the row says "Not installed"; that is not a fault.

Sites are summed up in one line and only listed when one has the wrong address. When a path is broken, the cause is named and the steps to fix it appear in order with a **Copy** button; you run them in Terminal. What the panel can do itself points to the **dnsmasq files** card below it. The resolver and dnsmasq files are under **How it works and its limits**. The panel checks from this Mac, so it can't confirm that Tailscale DNS is on in your phone. From Terminal: `macpanel sys dns`.

The second card, **dnsmasq files**, decides who can change dnsmasq, the program that answers `.lab` names. It runs as root, while the Homebrew folder it comes from can be changed by any program in your account.

- **Lock the files** moves a copy of the program and its configuration to `/Library/MacPanelDNS`, a folder owned by root. The card first shows the names and the address that will be answered, then asks for your Mac login password once. `.lab` names, and internet names while encrypted DNS is on, go unanswered for a few seconds. After that the answers are tested, and if something is not answered everything is put back as it was.
- **Needs an update** appears when the locked dnsmasq does not answer, when this Mac's Tailscale address changes, when Homebrew installs a newer dnsmasq, or when a panel release has a new script. Until a changed Tailscale address is updated, other devices can't open `.lab` sites, and dnsmasq can't start after the Mac restarts.
- **Change who is answered** opens or closes dnsmasq for your Tailscale devices.
- **Go back to the Homebrew way** uses the Homebrew service and files again.

A configuration with an option MacPanel does not know is not locked: the line is named, and nothing is changed. The commands are in the `macpanel dns` section of the macpanel commands chapter.

The third card, **Encrypted DNS**, is about site names on the internet, not `.lab`: turn it on or off, choose the provider, see its state, and test whether your DNS is intercepted. How it works is in the Encrypted DNS section of the Proxy chapter.

### The Processes tab
The list can be sorted by **CPU** or **Memory**, searched (name, PID, folder, port) and filtered to **Can be stopped**. Development processes show their project folder name and the ports they opened, so several `node` or `python` rows can be told apart. Only the folder name is shown, never the full path or the command arguments.

The **Stop** button (SIGTERM, after retyping the process name) is only there for your own development processes such as node, php and python. Processes kept alive by launchd, children of panel or Homebrew services, and programs inside another app's bundle can't be stopped here; all of these conditions are checked again right before the signal is sent. From Terminal: `macpanel sys procs` (top 40) or `macpanel sys procs --all`.

### The Disk space tab
At the top of this tab you choose *All disks*, *Internal*, or one of the external disks that are mounted now:

- **All disks**: usage of every disk (internal, external, network), whether it is an SSD or HDD, and its almost-full status. **View contents**, or **View contents and clean up** for the internal disk, opens that disk. Disks that were analyzed before but are not mounted now are named. macOS system volumes are hidden. From Terminal: `macpanel sys volumes`.
- **Internal**: folder usage on the Mac and cleanup. Click a folder name to see what is in it: the size of each part, when it last changed, and for apps when they were last opened. **Look in the home folder** starts at `~`. This page only counts, deletes nothing, and is for admins only. A `≥` means that macOS refused part of it or time ran out. From Terminal: `macpanel sys folder <folder>`.
- **An external disk**: a **Folders** tab (usage of each top-level folder and its share of used space) and a **Large files** tab (200 MB and up, searchable, the path can be copied). The contents are analyzed in the background with **Analyze now** (3 minutes at most) and the result is saved. The panel only reads; if time runs out the result is marked incomplete. Network disks and disk images are not scanned. From Terminal: `macpanel sys vol scan /Volumes/<name>` and `macpanel sys vol last`.

#### Cleaning up the internal disk
**Analyze again** scans everything at once.

- *Can be cleaned* holds caches that are safe to clear, with one **Review cleanup** button, then old installers and project dependencies. The total above them leaves out caches whose app is still running.
- *Needs your decision* holds large caches and one-off backups, apps, and large files.
- *Maintenance and history* holds the rest.

#### Mounting, unmounting, and ejecting disks
- **Mount**: external disks that are plugged in but whose volumes are not mounted appear under *Connected, not mounted* with the status **Not mounted**. **Mount** mounts them again (`diskutil mount`, no sudo). For APFS disks the panel mounts the volume inside the container, not the physical partition. EFI, Microsoft Reserved, recovery, and system volumes are not shown. Locked encrypted volumes are unlocked in Finder or Disk Utility.
- **Unmount**: the **Unmount** button on an external disk offers two choices. *Unmount only*: the volume disappears from Finder but the disk stays connected and can be mounted again from the panel. *Eject*: every volume on that physical disk is unmounted and the disk is powered down, so it is safe to unplug; it only shows up again after you plug it back in. Internal disks never get this button.
- **If the disk is in use**: the panel refuses to release a disk that holds the data of a running Docker (Colima) or that a backup is being written to; neither can be forced. If apps still have files open on it, their names are shown; you can still release the disk by ticking *Unmount even though it is in use* and typing `force`. Only this user's processes are checked, so macOS may still refuse when a system process (for example Spotlight) is using the disk; try again a moment later.
- **Eject a disk image**: a `.dmg` that is still mounted after installing an app has an **Eject** button. The volume disappears from Finder, but the `.dmg` file is not deleted. If an app from that disk image is still open, its name is shown; close it first. Disk images that the system or an app mounts outside `/Volumes` get no button.

Unmounting and ejecting require password re-verification, run as a background job, and are recorded in Activity. From Terminal: `macpanel sys drive list|check|mount|unmount|eject`.

### The Memory tab
This tab says in one sentence whether there is enough memory (using macOS memory pressure), then lists the biggest users and the services you can stop.

Swap and who holds it are at the bottom. A small amount of swap is one line. Above 1 GB it shows swap used out of the total and a table of up to 8 processes holding compressed or swapped memory (20 MB and up). The figures come from the CMPRS column of `top`, without sudo. macOS does not separate compressed memory from swap without root access, so the panel calls it "compressed/swap" and the total can exceed swap used. Each row gets a type:

- **Panel services** (MySQL, MariaDB, PostgreSQL, Redis, PHP-FPM, Docker/Colima, 9Router, Uptime Kuma, and others; child processes are merged into one row) have a **Restart** button, the same as the one on the Apps page. Its dialog names the effect and asks for your password again.
- **Your own apps** get advice to close them if unused, without a button.
- **macOS processes** (such as WindowServer, Finder, kernel_task) are marked "Part of macOS, leave it". Root background processes outside macOS (such as a VPN) are marked "System background process, leave it".

macOS can't be forced to empty swap: it is freed when the owning process quits or restarts. Leftover swap while RAM is free does not slow the Mac down. From Terminal: `macpanel mem swap`.

### The Packages tab
The tab opens on packages that were **Installed directly**. Libraries and other packages that came along because something needs them are under **All**. Other filters: **Has update**, **Can be removed**, **Held** (packages whose version is locked), then one per type. When a search only matches outside the active filter, a **Search all packages** button appears.

- **Update to ...** opens the Updates page on that package; the update itself is run there.
- Mac apps (casks) are not updated by the panel. Their row only names the available version, and **Details** has a `brew upgrade --cask <name>` command to copy.
- **Details** also has the website, every package that uses it, and what *Held* means.
- The list is kept for 30 minutes. **Check again** reads Homebrew again, for example after installing something from a terminal; **Reload** in the top bar only fetches the kept result. From Terminal: `macpanel update inventory`.

#### Removing packages
The **Action** column of each row shows one of three things:

- **Remove**: only for CLI tools and Mac apps you installed yourself that no other package uses, whose version is not locked, and whose service is not running.
- **Manage in Apps**: services listed on the Apps page; the button opens that service's row. Services are not removed from this tab.
- **A lock with the reason**: for example *Used by MacPanel* (web server, databases, PHP, Docker, DNS, Tailscale, tunnel, tools MacPanel calls), *Held*, *Still used by other packages*, or *Library*.

The *Used by MacPanel* list is computed from MacPanel's own code, so a tool that a MacPanel feature starts using is locked automatically.

Before removing, the panel shows a preview: the package removed, about how much space comes back, libraries that become unused, and the Brewfile line that is removed too. You then type the package name and enter your password again. Removal is never forced: if the package turns out to be in use, Homebrew refuses. For Mac apps, app data and settings are kept. If the package is listed in the Brewfile, its line is removed after the removal succeeds, and a copy `Brewfile.bak-<time>` is kept next to it.

Libraries are not removed one by one. The **Clean up unused libraries (N)** button is always there and becomes active when some libraries are no longer used. It shows the list and sizes, then runs `brew autoremove` after confirmation (type `autoremove`). If the list contains a package MacPanel uses, the cleanup is refused. If installed packages use those libraries, they are checked with `brew linkage --test` afterwards.

From Terminal: `macpanel pkg remove <name> [--cask]` shows the plan; add `--yes` to run it. `macpanel pkg autoremove` works the same way.

## Updates
The **Updates** page has four tabs: **Available**, **Package security**, **Support dates**, and **MacPanel version**.

The **Available** tab shows the result of the last check at once, with its time, also after a restart of the panel. When that result is older than 30 minutes, or packages have just changed, a new check runs in the background and the list replaces itself. The dialog, search, and filter you are using do not change.

- A package that was just installed leaves the list right away.
- A package whose state is not certain, for example because it was just unlocked, can be installed only after the next check is done.
- **Check again** waits for the new result. When a check fails, the old list stays and the page says so.

Everything that can be updated is divided over filters named like the side menu:

| Filter | Contents | How to update |
|---|---|---|
| New versions | A new runtime series (for example Node 28, PHP 8.7) | Installed side by side; old versions and the default stay as they are. |
| Runtimes | PHP, Python, Node, Go, pnpm within the same series | Per package. Moving to a new series counts as major: **Open in Runtimes** button. |
| Apps | Homebrew services (nginx, databases, Redis, Mailpit, ...), npm apps such as 9Router, and apps from the Docker catalog | Per package. Services restart briefly. The versions of databases are locked; their major versions are handled on the Databases page (**Open in Databases** button). npm apps: `package.json` and data are saved first and restored automatically if unhealthy; a major version can be chosen with a warning. |
| Tools | Command-line programs you installed yourself (gh, composer, ...) | Per package. A major version can be chosen (**Upgrade (major)**) with a warning and a release notes link. |
| Libraries | Dependencies Homebrew installed automatically | All at once with the **Update N libraries** button. The table shows old to new version and what uses each one. The **Skipped** part gives the reason: major version, version locked, or used by a locked package. A library skipped only because of a major version (including a minor change on a 0.x version) has its own **Update** button: the dialog shows old to new version, the programs that use it, and a release notes link. |

The number on the **All** filter is the total number of updates, libraries included. There, libraries are summarized in one row (how many are ready and how many are skipped) with a button to the Libraries filter. Every row links to its own page (Apps, Runtimes, Databases, or **System > Packages**). Empty filters are not shown.

**Version locked** (Homebrew calls it a *pin*) means a package is held at its version and is not updated along with other packages. MySQL and PostgreSQL are locked from the start. To update one, just press **Upgrade**: it is unlocked briefly and then locked again. **Unlock** is only needed when the package may be updated along from then on. When a library is used by a locked package, Homebrew does not rebuild that package, so it can fail to start after the library moves on. The panel therefore checks first: if Homebrew already has a version of that package rebuilt for the new library, both are upgraded together (the lock is opened briefly and always put back, also after a failure); if not, that library is skipped.

There is one exception: a small update that Homebrew's own records still call compatible. The panel downloads the new package without installing it and compares its library with the one in use: same file name, compatibility version not lower, every old function still there. If that is proven the library may move on; if not, it stays on hold. A change in how a function behaves cannot be seen this way.

Other packages can be held too, for example PHP when it needs a newer version of a held library. Its row says what holds it and has no Upgrade button; wait until Homebrew rebuilds the locked package.

Before you confirm, the dialog shows the **plan**: the requested packages, every other package that changes with them, version locks opened for the update, services that will restart, and what is skipped. Right before running, the plan is compared with `brew upgrade --dry-run`; if they differ, nothing is changed.

A backup is made first. When there is a complete backup from the last hour, that one is used. So a few updates in a row need only one backup. An update that touches a database always makes a new one. If the backup disk is not connected, the dialog says so and you have to tick a box to go on without a backup. An update that touches a database is refused without a backup that includes that database.

After the update:

- linkage of every package that uses an upgraded package is checked (`brew linkage --test`); broken ones are repaired automatically (locked ones are only reported);
- old versions are cleaned up only once everything is healthy, so programs still using the old version do not break halfway;
- running services that changed are restarted through the same path as the Apps page (loopback-only configs, for example Mailpit and Apache, are kept), and their listen addresses are compared with before the upgrade. If they widened (for example from 127.0.0.1 to all interfaces), the panel restores them; if they stay open, the service is stopped;
- the job status is **Done**, **Partly done** (some packages moved but something stayed behind, broke, or needs a look), or **Failed** (nothing moved). This is judged from installed versions, not only from Homebrew's exit code.

Configs an upgrade does not overwrite: `nginx.conf`, `redis.conf`, `my.cnf`, and the Netdata config in `/opt/homebrew/etc` stay yours (Homebrew writes `.default` examples). The default PHP-FPM `www.conf` that Homebrew restores is disabled automatically; Apache uses its own config outside the Homebrew folder.

From Terminal: `macpanel update check`, `macpanel update plan <target>` (plan, read-only), `macpanel update apply <target>` (`--no-backup` if the backup disk is not connected and you agree).

Updates run in the background and their progress appears in the bottom right corner. Each update asks you to retype the target name and re-verify your password. If one fails, **Jobs** shows the reason in one line; click the row for the full log.

### Package security
The **Package security** tab compares the composer, npm and pnpm packages of every project with the security holes that have been published. Projects are found in the sites folder, `~/Developer`, and the extra folders of the backup, by their `composer.lock`, `package-lock.json` and `pnpm-lock.yaml`.

- The most urgent project is on top. Open its row to see the packages, how serious the security holes are, and the version that closes them. **Show the security holes** lists the titles with a link to the original report.
- Packages that are only used while developing are listed separately, because they do not go to the server.
- A matching version does not mean that your app can be attacked; that depends on which part of the package it uses. Read the report to be sure.
- The panel does not update project packages. Run the command it shows in the project folder, test the app, then ship it as usual.
- Critical security holes in packages that go to the server appear in Alerts. For a project that stays as it is on purpose, choose **Stop reminding**.
- The check runs every week and can be turned off. Package names and versions are sent to Packagist and the npm registry, from a copy of the lock file in a temporary folder. Code, `.env` and the scripts of the project are not touched, and a registry address set by the project is not contacted. Private packages of composer and npm are taken out first, so their names are not sent and they are not checked; with pnpm they cannot be told apart, so their names are included.
- Without internet, the last result stays, with its date.

From Terminal: `macpanel audit list` and `macpanel audit scan`.

### Support dates
The **Support dates** tab says until when the versions of PHP, Node, Python, Go, the databases, Redis and Laravel on this Mac get security fixes, and what uses them. An alert appears 30 days before a version in use reaches its end; Laravel is only shown on this tab.

The dates come from [endoflife.date](https://endoflife.date) and are part of every MacPanel release, so nothing is downloaded. Versions that are not on that list are not shown.

### macOS updates
When macOS has found a new version of itself, this page shows it at the very top. The panel only tells you and does not install it, because that needs the Mac password and a restart. Install it in **System Settings > General > Software Update**, preferably after a backup. macOS decides when it checks.

### Automatic updates
The **Automatic updates** card above the list is off by default. When on, this Mac checks for updates every week (Sunday 04:00 by default) or every day and installs the safe ones only. **Only notify me** checks without installing anything.

Safe means a command-line tool from Homebrew's official catalog, a patch or minor step, and a plan that does not touch a service, runtime, database, network or container tool, security component, or a library one of those uses. Anything not recognized counts as not safe. These always wait for you: databases, PHP, Node, Go, Python and their managers, nginx, Apache, dnsmasq, Redis, Tailscale, Docker, mihomo, packages whose version is locked, major versions, libraries on their own, Mac apps, npm apps, macOS and MacPanel. While the feature is on, every row in the list says whether it will be installed automatically and, if not, why.

- **Backup.** Without a recent successful backup (36 hours for daily backups, longer to match your backup schedule) nothing is installed; you are only told.
- **Failure.** If one tool fails, the rest is not continued and installs stop until you press **I checked it, continue**. Homebrew has no way back to the old version, so the panel does not promise one.
- **One job at a time.** While a backup, a panel job or Homebrew is working, or a service has a problem, the run is postponed.
- **The Mac was off.** A missed run is caught up once, about five minutes after you log in, no matter how many were missed. After a power cut the Mac waits at the login screen and catches up only after that login, also when the FileVault disk was already unlocked over SSH (see **The Mac is unreachable after a restart**). After sleep, it catches up once the Mac wakes.
- **No internet.** It tries again every 15 minutes for about 12 hours of awake time, then waits for the next scheduled run.
- **Notifications.** One summary per run through phone notifications if you turned them on, whatever alert level is chosen there. The same updates are not reported twice.

The time is approximate: the scheduler looks every five minutes. It is the user LaunchAgent `com.macminiops.auto-update`, without `sudo`, and is removed when the switch is turned off or MacPanel is uninstalled. From Terminal: `macpanel update auto status`, and `macpanel update auto preview` to see how each update is judged right now without changing anything.

### The MacPanel version
The **MacPanel version** tab shows the current version, when it was installed on this Mac, and whether there is a newer one.

- **What's new** appears when there is a new version. You can read it before you install. When you skipped a few versions, the changes of all of them are shown.
- **Version history** has every version and its changes, with the time it was installed on this Mac. Updates that failed or were cut off are listed too, and so are installs from Terminal.
- The history is recorded from MacPanel 1.8.0 on. Older installs come from the panel log when it still has them, so some may be missing.
- When the notes of a version do not exist in your language yet, that version is shown in the other one and says so.

After an update that worked, the **Available** tab shows the link **See what's new** until you open or close it, for at most 7 days.

The version number is also at the very bottom of the side menu and in the **About MacPanel** card (Settings), with a copy button for bug reports. `v0.2.0` is exactly that release, `v0.2.0-3-g1ef14f4` is three commits later, and the ending `-dirty` means that the code in `~/MacPanel/server/panel` was changed before it was built. The sign-in page does not show the version.

The panel looks for a new version twice a day with `git fetch`. When there is one, the alert bell says so, and a card at the top of this page shows the **Update MacPanel** button with the link **See what's new**. Nothing is installed until you press that button.

What happens next:

1. The new version is downloaded finished from its release page and checked, in a separate folder. If it is not there yet or the download fails, it is built on this Mac when Go, Node and pnpm are installed, which takes a few minutes. The current panel stays usable.
2. Panel jobs that are running are allowed to finish.
3. The old version, MacPanel's nginx configuration and the panel database are saved in `~/.config/macminiops/self-update/previous`.
4. The new version is installed and the panel restarts briefly. This page reconnects and reloads by itself.
5. The new panel is checked. If it does not answer, the old version is put back by itself and this page says why.

Sites, databases and accounts do not stop. nginx files you changed yourself are not overwritten: the new version is saved next to them with the ending `.new`.

The update is refused before it starts when a job is still running, when less than 1 GB is free (3 GB when it has to be built here), or when you changed the code in `~/MacPanel/server/panel`; the message names the files. If the Mac goes down halfway, press the button again.

When the page says that the finished build could not be downloaded, try again in a few minutes: right after a release it can still be on its way. A package that does not pass its checks is never used, and is not replaced by building; the reason is in the update log. A copy that follows the branch `main` always builds.

From Terminal: `macpanel update panel` shows the version and the result of the last update, `macpanel update apply panel` starts one. `macpanel update panel --notes` prints the notes of the newest version that was fetched (JSON), without internet. The log is `~/Library/Logs/macminiops-self-update.log`. If the panel cannot be opened at all: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`.

# Account and security

## General settings
The **Settings** menu (System group) has five tabs.

**General**
- **Panel name**: shown on the login page, the side menu, and the tab title. Only an admin can change it.
- **Theme**: Follow system, Light, or Dark for the device in use (saved in the browser). An admin can also set a default theme for devices that have not chosen one.
- **Style** (Appearance card): six ready-made looks (Studio by default, Konsol, which is neutral, Repo with title bars on its boxes, Mainframe with square corners, Terakota, and Laut Malam), each with a light and a dark version. A style only changes colors, fonts, and shapes; the menu layout and functions do not change. A device that has already chosen a style keeps its choice.
- **Accent color**: choose from eight colors or your own. The color is adjusted automatically (darker or lighter) so text stays readable in the chosen style and mode, so any color is safe to use. The style, accent, and mode choices are saved in that device's browser only.
- **Panel logo and favicon**: choose one of 17 icons (which follow the accent color) or upload your own image (PNG, JPG, or WebP, maximum 2 MB). The image is cropped square and scaled down to 128 px; SVG is not accepted. The logo appears in the side menu and on the login page, and the browser tab icon (favicon) changes with it. Saved in that device's browser only.
- **Installation health**: the parts of MacPanel that are ready, and the ones that still need you.

**Domains**
- **Local domain**: the suffix of site addresses, and **Public domain** to open sites to the internet on a domain of your own (see the Websites chapter).

**Notifications**
- **Phone notifications**, **Telegram**, the **weekly summary**, and the **alert thresholds** for temperature and memory (see the Monitoring chapter).

**API tokens**
- Tokens for AI agents and automation (see the API and AI agents chapter).

**About**
- The version of MacPanel and how to uninstall it.

Display name, avatar, password, and 2FA are in **My profile** (the profile menu in the top right corner). Active sessions, sign-in history, and trusted devices are on the **Security** page.

The name, the default theme, and the automatic sign-out time can also be set from Terminal on this Mac. The `panel` program is not on the PATH, so create an alias first (this applies to every `panel` command in this guide):
```
alias panel=~/MacPanel/server/panel/panel
panel settings get
panel settings set name "My Panel"
panel settings set theme system|light|dark
panel settings set session-idle 15|30|60|240|720   # minutes
```

## Login
- Passwords are stored with argon2id.
- Wrong attempts are limited per 15 minutes: 5 for one account from one IP address, 20 for one account from all addresses, and 10 from one IP address. 2FA codes are limited to 5 per account. Trusted devices and sessions that are already signed in have their own count, so guesses from elsewhere do not lock them. Changing that account's password clears the lock.
- The panel signs out on its own after 30 minutes without use, and at most 12 hours after sign-in. Admins can change the time on the **Security** page.
- One minute before that, a warning appears with a **Stay signed in** button. Typing or clicking in another panel tab counts as use. Running jobs are not interrupted, and after you sign in again the page you had open comes back.
- With 2FA on, a TOTP code (Google Authenticator or similar) is requested at login. Each code can only be used once.
- During initial setup, a QR code with the 2FA key and 10 recovery codes are shown **once**. Keep the recovery codes somewhere safe (a password manager). Each recovery code is valid only once.

## Turning 2FA on and off
In **My profile**, the *Two-step verification (2FA)* card:
- **Turning off** requires your password and a current 6-digit code (or one recovery code). All other sessions are signed out and all trusted devices are revoked. After that, the account signs in with only a username and password.
- **Turning on** asks for your password again, then shows a QR code with a new key. Scan it with the authenticator app on your phone, then type the 6-digit code that appears there. Once active, 10 new recovery codes are shown **once**; the old codes no longer work.
- **The panel is open on the same phone** as the app, so there is nothing to scan: press **Copy** next to the key, then choose "Enter a setup key" (time-based type) in the app.
- Turning off 2FA lowers security. It is only recommended if access to the panel is already restricted to a private network and you accept the risk.

From Terminal on this Mac:
```
alias panel=~/MacPanel/server/panel/panel
panel user 2fa off <name>
panel user 2fa on <name>       # shows a QR code, the key, and recovery codes once
panel user passwd <name>       # change the password; all sessions are revoked
```
The QR code in Terminal needs a window that is wide enough; a narrow window shows only the key. Add `--lang en` for output in English.

## Trusted devices
On a full login, tick **Trust this device**. That device then only needs a username and password for 30 days.
- Each account has a maximum of 10 trusted devices.
- A new session from a trusted device still asks for password re-verification for dangerous actions.
- Revoke one or all devices on the **Security** page. Changing the password or deleting the account revokes all of them.
- Risk: a person who holds a trusted device and the password can sign in without a 2FA code until that device is revoked.

## Security page
The **Security** menu (Access and security group) has four cards. Profile only links here.

**Active sessions.** Every browser signed in to your account: browser and operating system, the Tailscale device name when it is known, IP, sign-in time, and last activity. The session you are using is marked **This device**; to end it, use **Sign out** in the profile menu. **Sign out** ends one other session, **Sign out all except this one** ends all of them. Both ask for your password again if you have not confirmed it in the last 15 minutes, and are recorded in Activity.

Below the list, admins choose **Sign out automatically after**: 15 minutes, 30 minutes (default), 1 hour, 4 hours, or 12 hours. The choice applies to every account, right away to sessions that are already open, and asks for the password again.

**Sign-in history.** Records from the last 90 days of the audit trail: succeeded (password + 2FA, without 2FA, or trusted device), wrong password, wrong 2FA code, blocked after too many attempts, and signed out. Filter by result; the list loads 25 records at a time. Each row shows the time, result, account name tried, IP with the Tailscale device name, and browser. Admins see all accounts, including account names that were tried but do not exist; read-only accounts see only their own history. Older records (from before this feature) have no browser data and show `-`.

**Trusted devices.** As above: revoke one or all.

**Devices allowed to open the panel** (admin only). Limits the panel to the checked Tailscale devices; other devices on your Tailscale get 403 from nginx. This Mac and local access (127.0.0.1, ::1) are always allowed. Safeguards:
- The device you are using cannot be removed from the list (so you cannot lock yourself out), and the list cannot be empty.
- Saving asks for your password again. The old file is kept as a dated backup in the nginx folder (latest 10), the new list is written atomically, then `nginx -t` and a reload run. If either fails, the old file is restored automatically.
- Changes are recorded in Activity (`panel_access_set`, or `panel_access_enable` the first time it is turned on).
- If the panel still uses the general Tailscale restriction, the card shows **Not enabled**: every device on your Tailscale is checked, and **Enable** replaces that restriction in the panel config with this list (with the same safeguards).
- If the Tailscale device list cannot be read, or the panel config is not recognized, the card only shows the state and changes nothing.
- Addresses in the list that are not current devices on your Tailscale (for example a device removed from Tailscale) are listed separately and can be kept or dropped.

### Sign-in alerts
Alerts appear under the **Alerts** button in the top bar and, when notifications are on, are sent to your phone:
- **Repeated failed sign-ins**: 5 or more wrong passwords or 2FA codes within 15 minutes (all accounts). If any attempt was refused because of a lockout, the alert becomes important. It clears itself after 15 minutes without new attempts.
- **Sign-in from a new device**: a successful sign-in from an IP the account has not used before. Only once per device; an account's first sign-in is the baseline, and earlier sign-ins in the audit trail count as known devices. Shown for 24 hours, or until you choose **This was me** (**Recognized** for another account) on the Security page.

## Re-verification for dangerous actions
Actions such as deleting a site or database, viewing credentials, changing configuration, and installing apps ask for your **password again**. Once it is correct, other actions go through without asking again for 15 minutes. Wrong guesses are subject to the same rate limiting as login. Delete actions also ask you to retype the name.

## Roles
A role sets what an account may do. Its sites and databases are chosen in each account.

Two built-in roles cannot be changed:
- **Admin**: all actions.
- **Read-only** (`viewer` in Terminal): can only view; cannot change anything, see credentials, or read the logs of apps, workers, cron jobs and containers. Buttons and fields that change something stay visible but cannot be used; the banner at the top of the page says why. Searching, filtering, opening, copying and reloading still work. Activity shows everything except the sign-ins of other accounts. Attempts with a mistyped name are hidden too, because that name can be a password. A read-only account can still manage its own account: profile, password, 2FA, sessions, and trusted devices.

### Your own roles
Open **Users**, the **Roles** tab, then **Create role**. Start from an empty role or copy one, turn on its rights, and choose the role when you add or manage an account. Two examples are included, which you may change or delete: **Manager** and **Deploy**.

| Right | What it allows |
|---|---|
| **View sites, logs, and traffic** | Opens the pages of the chosen sites. The other Website rights need this one |
| **Deploy** | Gets the latest code and runs it, goes back to an older version, sets up Laravel |
| **Settings and nginx config** | Domains, PHP version, access, rewrites, SSL, error pages, maintenance mode, nginx config, pausing the site |
| **Contents of .env** | Reads and changes `.env` |
| **Test copies** | Creates, updates, and deletes copies on the Branches tab |
| **Webhook** | Sets up automatic deploys. Needs the Deploy right, because every push runs a deploy |
| **Queue** | Views failed Laravel jobs, retries them, or deletes them |
| **Backup and restore** | Makes database dumps and restores them |
| **Database passwords and users** | Views and changes passwords, manages database users |
| **View the sign-in history of all accounts** | Without this right, people only see their own history |

- What is not part of the role is not shown: the account only sees the menus, tabs, and buttons that it may use.
- When the rights of a role change, its accounts have to sign in again.
- **Disable role** signs out all its accounts, and they cannot sign in until the role is enabled again. Its rights, sites and databases are kept. A role that is still in use cannot be deleted.
- New rights in later versions always start turned off in roles that already exist.

Limits that apply to every role you make:
- **Always admin only:** accounts and roles, adding, removing and cloning sites, opening a site to the internet, **Under attack**, isolation, the WAF, the network, outgoing connections of test copies, SSH keys, workers and cron, and updates.
- The type, folder and port of a site are locked, also in the nginx config and when restoring an older version; only an admin can add a domain outside the local suffix.
- Copying data into a test copy and restoring a database only work for the databases you picked, even when `.env` names another one.
- These accounts have no API tokens.

Only give rights marked **Risky** to people you trust. A deploy runs the project's code with your Mac account, so whoever can change that code can read other files on this Mac. Isolating the site narrows this, but not for a static site: its build always runs without isolation. When you choose sites for an account, sites that are not isolated are marked.

**Operator** accounts from before version 1.18.0 get the role **Manager**, with the same rights, sites and databases. If the panel goes back to a version before that, rights and disabled roles are unknown to it: these accounts become full operators of the sites that were picked for them, and accounts whose role is disabled can sign in again. Disable the accounts themselves first if that must not happen.

## Managing users
The **Users** menu (admin only):
- **Add user**: choose a name, a role and, for a role of your own, its sites and databases. The panel creates a **temporary password** (shown once), or you enter one yourself (at least 12 characters). Hand it over through a secure channel.
- Each account shows its **last sign-in** and the number of **active sessions** (not expired and not past the automatic sign-out time).
- On first sign-in, a new account can only **change the password** (and set up 2FA); all other menus are locked until the password is changed. A new account does not use 2FA yet; its owner turns it on in My profile.
- **Manage** an account: change the role, disable or enable it, reset the password (temporary, must be changed), turn off 2FA (e.g. lost phone), and delete (retype the name).
- Changing the role, resetting, or disabling signs out all sessions and revokes that account's tokens and trusted devices.
- Safeguards: none of these can be done on your own account, and at least one active admin must always remain.
- All actions require re-verification, are recorded in Activity (without passwords), and are not available via API token.

## Managing accounts (from Terminal on this Mac)
```
alias panel=~/MacPanel/server/panel/panel
panel user add [--role admin|viewer] <name>
panel user list
panel user role <name> admin|viewer
panel user rename <old> <new>
panel user disable|enable <name>
panel user reset <name>        # temporary password, shown once
panel user remove <name>
panel audit verify
```
Adding an account shows a QR code, the key, and recovery codes only once. Change your own password in **My profile**.

Your own roles cannot be chosen from Terminal: do that on the **Users** page, because the sites and databases are chosen there too. `panel user role` ends all sessions of that account and revokes its API tokens. `panel token create` only accepts admin and read-only accounts, and a token for a read-only account always has the scope `read`.

## WAF
The **WAF** menu shows suspicious requests to your sites: the kind, the IP address, the site and the time. Its rules recognize looking for secret files (`.env`, `.git`), SQL injection, script injection, attempts to leave the site folder, attempts to run commands, and scanning tools.

On the **Per site** tab you choose what happens to the attacks that these rules recognize:

- **Log only** (default): attacks are logged in the Summary, but not refused. When no ordinary request shows up for a few days, change it to **Block**.
- **Block**: attacks are refused and logged.
- **Off**: attacks are not looked for, and the limits per visitor and for sign-in do not apply. The block list still applies, and visits are still counted in Analytics.

The rest of this menu:

- **Limit per visitor** refuses (429) an IP that asks faster than you chose. **Limit sign-in attempts** allows 10 submissions a minute to the usual login pages.
- The **Block list** tab holds whom you refuse or allow yourself. It takes effect at once, whatever is chosen under **Per site**, on all sites or only on the sites that you choose. Press **Add to the list** to fill it in. Blocking the same thing for another site adds that site to the existing row. Every row says how many requests it refused. You can block:
  - An **IP address** or a range. An address can also be **always allowed**: it is not checked by the rules and not limited. One address can have two entries: one for all sites and one for chosen sites, for example blocked on all sites but allowed on `toko`. On that site the entry for chosen sites wins. Every entry has its own row, and **Remove** takes away that row only. This Mac itself cannot be blocked, and the address of the device you are using can only be blocked on chosen sites.
  - A **browser (user agent)**: a part of the name is enough, for example `AhrefsBot`. Good against bots, but the name is easy to fake.
  - A **page address**: `/admin` closes that page and everything below it, `/*.sql` closes all `.sql` files. An IP that is always allowed can still open them.
  - A **country**: block one, or choose **Only these may enter**. The country is only known for visitors through public access, because Cloudflare names it.
  - A MAC address cannot be used: it is never sent over the internet.
- **Recent visitors** shows the addresses that really opened your sites in the last 24 hours, with a **Block** button. Use this list instead of a page like whoer.net: there you may be seen with an IPv4 address while you reach your site over IPv6. Through `.lab` the address is the Tailscale address of the device.
- For a visitor with an IPv6 address, the **Block** button offers its /64 range first, because a device often changes its address inside it. When you type an address on the **Block list** tab yourself, only that address is blocked; write the range if you need it, for example `2001:db8:1:2::/64`. Addresses of a VPN such as WARP are shared and change, so blocking one does not keep somebody out for good.
- **Not covered** means that a site has nginx settings of its own and is missed by the WAF. Press **Cover them**: one line is added to its settings, nginx checks it, and a copy of the old settings is kept.
- **The old WAF settings were damaged** appears when the settings file, or a part of it, cannot be read, for example after an editing mistake. The parts that are still right stay in use, and a copy of the old file is kept at the address given there. Check the block list and the settings per site, and fill in what is missing; the message goes away once you add something to the list or press **Close**.
- **Find a request number** (**Summary** tab): a visitor who is refused sees a number on the page. Enter it here to see the address, the page and the reason. A number can be found for as long as the raw log is kept.
- Through public access, the IP that is looked at is the visitor's real one.
- The panel is left out, so that you cannot lock yourself out.
- The **Summary** tab has a chart of what was refused and what was logged, by kind, site, IP, country and the pages tried most often. How long this is kept is set under **Analytics**.

### Form contents
The rules above only look at the page address and the browser name. What visitors send in forms is checked separately, and only at public addresses. Once a site is opened to the internet, the check turns itself on in **Log only**. It never changes to **Block** by itself, also when the WAF rules of that site are on **Block** already.

The setting is on the **Public** tab of each site, on the **Form contents** card. A summary of all sites is under **WAF > Per site**.

- **Log only**: what looks like an attack is logged, but still reaches the app.
- **Block**: what looks like an attack is refused before it reaches the app. A visitor who is refused sees a request number.
- **Off**: form contents are not checked.

**Changing to Block.** An ordinary form can look like an attack too, for example a text editor that sends HTML. So look at **Ready for Block?** on that card first:

1. **What was found** has one row for each page, field and kind of finding. What visitors send is never recorded, only the name of the field. A `*` stands for a number or a code that changes, such as the number of a row in an import.
2. When a row really comes from your site, press **Allow**. Choose **Only this finding**, or **Everything on this page** for a page that does not need to be checked at all. What you allowed is under **What you allow**, and **Check again** takes it back.
3. Wait until it has been checked for 7 days and nothing would be refused any more, then press **Change to Block**.

**What is not checked.** This is passed on to the app, and a part of it is counted under **Passed on without a check**:

- anything over 128 KB
- the contents of uploaded files
- the contents of WebSocket messages
- compressed contents
- a submission with more than 5,000 fields, or one that arrives while the check is busy

**When the check stops**, the site stays open and its form contents reach the app without being checked, also in **Block**. The panel starts it again. When that does not work, you get an alert.

**When the check hangs**, the panel notices because it looks every 15 seconds, and restarts it. Until then visitors may wait a little: at most about 2 seconds per request in **Block**, and 0.2 seconds in **Log only**. After that the request goes on without being checked.

The WAF holds back common attacks. An app with a security hole is still unsafe and has to be fixed.

The check uses Coraza with the rules of the OWASP Core Rule Set.

### Automatic blocking
An address that attacks a public site is blocked for 1 hour, or for 24 hours if it attacks again within 7 days. This is on from the start, and applies whatever is chosen under **Per site**. Its settings are on the **Block list** tab, on the **Automatic blocking** card.

- **The limit** is 20 signs of an attack in 5 minutes. Choose 10 to be stricter, or 50 to be looser.
- **What counts**: attacks that the rules recognize, form contents that look like an attack, failed sign-ins, and pages that do not exist or that you closed. The same page counts once, except for a sign-in. Missing images and style files do not count, and neither do search engines that open old pages.
- **Form contents** count in **Log only** and in **Block**. So that somebody who writes an article is not blocked:
  - What counts is a request with a new kind of finding: one that this address did not send in the last 5 minutes. Somebody who writes repeats the same findings, while an attack tool keeps trying something else.
  - An address is blocked after 10 such requests in 90 seconds, whatever limit is chosen. Next to other signs, forms make up at most half of the limit.
  - Findings in input of more than 100 characters do not count, because attack tools send short input. In **Block** the request is still refused.
  - What you allowed does not count.
  - The same finding from at least 3 visitors on 2 different days, who did nothing else that is suspicious, is marked **Probably ordinary** and no longer counts. This mark opens nothing: the input is still logged, and still refused in **Block** until you allow it.
- **Never blocked automatically**: visits through a `.lab` address or Tailscale, and the addresses that you **always allow**.
- For IPv6 its /64 range is blocked, because a device often changes its address inside it.

Press **Manage** next to an address to see what it did. For forms this is the page, the name of the field and the kind, not what was sent. Then choose:

| Button | What follows |
|---|---|
| **Unblock** | It can open the sites again. Its count starts from zero, and it is blocked again if it attacks again |
| **Always allow** | Never blocked automatically, not checked by the rules, and not limited. For addresses you know, such as your office |
| **Block for good** | Moves to the block list and does not run out |

Turning automatic blocking off lets in every address that it is blocking. Your own block list does not change.

#### Your home's internet connection
A phone or laptop at home that opens the public address of your site comes from the internet address of your home, like any other visitor. The switch **Do not block this home's internet connection** keeps that address from being blocked automatically. It is on from the start.

- **When the panel asks**: only when it is about to block somebody, or when you press **Check now**. It asks Cloudflare which IPv4 address this Mac uses, and remembers the answer for 10 minutes. Nothing else is sent, and no visitor addresses.
- **While the proxy of the panel is on with All apps chosen**, this one question leaves straight over the home connection, because through the proxy the address that is seen is the one of the proxy. It goes only to `1.1.1.1`, without looking up a name. Other apps keep using the proxy.
- **When the address cannot be checked**, nobody is left out. That is the case while the Mac uses another VPN, a Tailscale exit node, WARP for all apps, or Strict mode. When Cloudflare does not answer, the last answer counts for 1 hour at most.
- **If your home was blocked anyway**, press **Check now**. Once its address is known, the block is lifted and recorded in History. A block that you made yourself is never lifted.
- **The other WAF rules still apply** to your home: attacks that the rules recognize, the limit per visitor, and the block list.
- Some internet providers use one IPv4 address for many customers. If yours does, the other customers at that address are not blocked automatically either. Turn the switch off if you do not want that; the stored address is deleted too.
- Over IPv6 this Mac recognizes its home network by itself without asking, and that network is never blocked automatically.

### Known bad addresses
Some addresses are known to be used for crime before they ever reach your site. The **Known bad addresses** card under **WAF > Block list** refuses them on all sites, whatever is chosen under **Per site**. It is off at first, and blocks right away once it is turned on.

| Source | What it has | Chance of blocking the wrong ones |
|---|---|---|
| **Spamhaus DROP** | Networks that were hijacked or are rented for spam and crime | Small |
| **CINS Army** | Addresses that were seen attacking other networks lately | Larger, for example when a home address has a new user |

- Choose one or both. Turning on a source means that you agree to its terms; the card links to them.
- **Never refused**: the internet address of your home that the panel knows, Tailscale, and the addresses that you **always allow**.
- **When a visitor you know is refused**, press **Always allow** under **Recent visitors** or **Latest events**.
- The Mac downloads the lists once a day. **Update now** works 1 hour after the last download at the earliest, as the terms of the sources ask.
- When a download fails, the old list stays in use. The Alerts bell tells you after 2 days, and after 7 days the list is no longer used until it can be downloaded again.
- **The addresses of visitors are not sent anywhere.** They are compared on this Mac. The sources only see the internet address of this Mac when it downloads.
- The lists do not catch attackers who use a home connection, or addresses that nobody knows yet.

### Under attack
For one site that is being flooded with requests. The site stays open, but the browser of every visitor is checked first. Turn it on in the **Public** tab of the site, on the **Under attack** card, and choose for how long: 1 hour, 6 hours, 24 hours, or until you turn it off. With a time limit it ends by itself.

While it is on:

- **Visitors** from the internet see the check page for a moment, then the site opens by itself. Whoever passed is not checked again for 6 hours, unless their internet address changes. Visitors who turned JavaScript off cannot get in.
- **APIs and webhooks** are held back too, because a program cannot get past that page. Add their addresses to **Excluded addresses**, for example `/api` or `/webhook`. An address covers everything below it, and can be added before the mode is turned on.
- **The speed of each visitor is limited**: 20 requests a second after the check, and 5 a second at excluded addresses. Whoever goes faster gets a 429.
- **Search engines** cannot read the site. That is why the panel reminds you when this mode is on for more than 24 hours without a time limit.
- The `.lab` addresses and Tailscale are not checked.

The card shows how many times the check was passed and about how many requests were held back. What was held back does not count as a visit in Analytics.

When the check page does not work, the site stays open and only the limit on the speed holds visitors back, at 5 requests a second. The panel tries to start it again and tells you in the Alerts bell.

**What it cannot do:**

- An attacker with a real browser can still get through. Only the speed is limited then.
- The requests still reach the Mac through your home connection. When the connection itself is full, use **Emergency mode**. For your own domain at Cloudflare, the **Under Attack** mode in the Cloudflare dashboard stops them before they reach your home.

### Emergency mode
When **Under attack** is not enough, or all of your sites suffer, open **WAF > Summary**. The **Emergency mode** card closes all public addresses at once, in two steps. The `.lab` addresses and Tailscale stay open in both.

1. **Show the maintenance page**: visitors from the internet see an "under maintenance" page on every site. Outside services that call your sites, such as payment webhooks, are refused too.
2. **Cut off completely**: appears after the first step, for when the Mac still cannot keep up. All public addresses are cut off, so no request from the internet reaches the Mac. Visitors see an error from Cloudflare, and the GitHub webhook stops as well.

**Open again** brings everything back:

| Kind of address | After it was cut off and opened again |
|---|---|
| Permanent address | Back at the same address |
| Temporary address without a time limit | Open again with a new address |
| Temporary address with a time limit | Not opened again automatically. Open it on the **Public** tab of the site |

This lasts until you open everything again, also when the Mac restarts. While it is on, the Alerts bell reminds you.

### Protection history
The **History** tab records who was blocked automatically and who changed something: emergency mode, Under attack, Known bad addresses, sites that were opened or closed, WAF rules, and the block list. **Details** shows the requests that got an address blocked. It is kept for as long as the records of IP addresses under **Analytics**. The addresses of visitors are not sent out of this Mac.

### Testing the protection
On the **Per site** tab, press **Test**. This Mac sends one example of every attack to its own site, then shows which were refused, only logged, or got through. The examples are harmless, do not reach the app, and are left out of the statistics. When they are only logged, the button **Change to Block** is right there.

### What the WAF does not do
The rules under **Per site** only look at the page address and the browser name, and form contents are only checked at public addresses. The WAF stops bots and careless attacks; it does not replace a secure app.

## Activity log
The **Activity** menu records every action: who, what, when, and from which IP. Records are cryptographically linked so that silent changes or deletions can be detected.

### History storage
The panel's history **does not pile up without limit**: the panel trims it by itself about every two hours. The **History storage** card at the bottom of the Activity page shows the size of the panel database, plus the number of records, the oldest date, and the retention of each kind (audit trail, job history, system metrics, network metrics, connection quality, hardware readings).

- The **audit trail** is kept for 365 days and the **job history** for 90 days by default; both always keep the newest records (at least 1000 and 200 rows) so they never go empty. Network and hardware metrics stay at 7 days and cannot be changed.
- An admin can change the audit retention (**90 to 3650 days**; the lower limit protects the security trail) and the job history retention (**7 to 3650 days**). A corrupt or out-of-range value falls back to the default, never to a value that deletes more.
- A shorter retention only takes effect at the next trim. The **Delete now** option trims immediately and asks for typed confirmation because the deletion is permanent. Jobs that are running or queued are never deleted. A change needs re-verification and is recorded in Activity (`retention_set`).
- **Deleting job history** (admins only): the trash icon on each row deletes one entry with its output. **Delete failed** (failed, timed out, interrupted, or partly done) and **Delete all finished** delete in bulk after you type `delete`. Queued or running jobs cannot be deleted.
- **Trimming the audit log** (admins only): audit entries cannot be deleted one by one, because each entry is locked to the previous one with a hash. The trimming section under the Audit table drops every entry before a chosen date, always from the oldest end, so the hash chain can still be verified. The newest entry is always kept.
- Both ask for re-verification and are recorded in Activity.
- Application log files (nginx, databases, and so on) are managed separately by the daily `logrotate` outside the panel, not by this card. It only handles the logs of MacPanel and the services it manages; logs of other programs are left alone.

### Background jobs and history
Long actions (installing or removing a Docker app, installing PHP or a runtime, backups, updates, changing the database version, deploys) run in the background, not in a browser tab. Closing or reloading the page **does not cancel them**.

- **The Jobs button** in the top bar shows the number of queued or running jobs. Clicking it opens **Jobs and history** with the tabs **All, Running, Queued, Done, Failed, Timed out** and their counts (the Interrupted and Partly done statuses are included in the Failed tab). Click a row to open its details. The list contains the 50 most recent jobs plus all that are still active; **All activity** opens the full history with search.
- **The job tray** (bottom right corner) shows each queued or running job: the name in plain language, how long it has been running, and the latest output line (e.g. image layer download). After the page is reloaded or opened from another device, the tray reloads the jobs that are still running. Successful ones disappear on their own; failed ones stay visible until you close them.
- **Queued**: long jobs run one at a time. The second one has the status **Queued** (with an explanation) until the first finishes, then changes to **Running**. Quick actions, such as pausing a site, only wait 20 seconds. After that the panel answers that nothing was changed; try again when the job is done.
- **Activity > Jobs and history** is a table of all jobs: time, name, user, status, and duration. The **Details** button opens the full output, the time spent waiting in the queue, the exit code, and a copy button; for jobs that are still running, the output updates live. The shortcuts above the table filter by status.
- **Interrupted**: if the panel is restarted while a job is running (e.g. when the panel is updated), that job is cut off and marked Interrupted. Run the action again; installs are safe to repeat.
- Job output is redacted of passwords and tokens, and image download logs are condensed (one line per layer) so the history does not bloat.

## Security model in brief
- The panel only listens on loopback and is only exposed through nginx to the private network.
- The panel does not run as root and does not use a shell for its commands; it only calls fixed `macpanel` commands with validated arguments. Shell tasks in Workers and cron are the exception: they contain your own script.
- Features that need `sudo` ask for the Mac login password, use it once through stdin, and do not store it. After 5 wrong passwords within 10 minutes, attempts are refused for a while.
- The only MacPanel parts that run as root are the ones you install yourself: the port-blocking helper, the service that proxies all apps, and `dnsmasq` (for `.lab` DNS) once it is locked under **System > DNS**. `tailscaled` from Homebrew, and `dnsmasq` until it is locked, also run as root, although your account can change their files. The limits are described in `SECURITY.md`.
- A site that is opened to the internet runs isolated, unless you turn that off: if it is broken into, its code cannot read other files on this Mac. How it works and its limits are in the Website chapter, "Isolation of a site".
- There is no web terminal or file manager.
- Database passwords are never sent to the screen unless you request them through a verified action.

## Quick search

The **Search** box in the top bar opens a search for pages and tabs (e.g. "tailscale", "clean cache", "crontab"), sites, services, databases, tasks, and document titles. Shortcuts: `Ctrl K` (or `Cmd K` on a Mac) from anywhere, or `/` when you are not typing. Arrows select, Enter opens, Esc closes. Site and service data is loaded when the search is opened and cached briefly; admin-only pages do not appear for the read-only role.

## Language

The panel is available in Bahasa Indonesia and English. Choose the language from the profile menu (top right corner), the My profile page, or the login screen. The choice is saved to your account so it follows you to other devices; on the login screen it is only remembered in this browser.

The order of resolution: the account's choice, then the browser language, then Indonesian. The interface, this guide, dates and times, hardware/network/service-exposure alerts, the disk cleanup catalog, job titles, and error messages follow the chosen language. Job logs are translated line by line when shown; lines from other tools (brew, npm, Docker) appear as they are, and the copy button copies the original output. The language of phone messages is chosen separately in **Settings > Phone notifications**. Text that has no translation yet is shown in Indonesian.

How to add a language is described in `CONTRIBUTING.md` in the MacPanel repository.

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

# Troubleshooting

## `https://panel.lab` does not open
1. Make sure your device is connected to the private network (Tailscale is on).
2. Make sure DNS for the `.lab` domain points to this Mac (Split DNS). Check with `dig panel.lab`.
3. Certificate warning: install and trust the local CA (mkcert) on your device. The steps for iPhone and iPad are in the Websites chapter.
4. A **403** response means you are accessing from outside the private network, or your device is not in the list **Devices allowed to open the panel** (Security page).
5. A page that says **MacPanel is restarting** and does not go away after a few minutes (code **502**) means nginx is running but the panel does not answer. In Terminal on the Mac, run `macpanel setup check --lang en`; it names the part that has a problem. If the panel still opens, the same list is in **Settings**, on the **Installation health** card, with the reason and the next step for each part.

## The panel is not running
The easiest way: run `./install.sh --yes` again from `~/MacPanel/server/panel`. The installer downloads the panel again (or builds it, when your code is not exactly a release), starts it, and then checks every piece. Your data and settings are not touched.

To restart the panel only, choose **Restart MacPanel** in the menu bar icon, or in Terminal:
```
macpanel restart
macpanel logs        # the reason, when the panel still does not respond
```
If that command does not exist (version 1.9.1 and older), use these two:
```
launchctl bootout gui/$(id -u)/com.macminiops.panel
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.macminiops.panel.plist
```
If the second command answers `Input/output error`, the old panel has not finished stopping; wait a few seconds and repeat it. Do not use `launchctl kickstart -k`, because it force-kills the process. The panel log is at `~/Library/Logs/panel.log`.

## A site shows 403, 500, 502, or 503
The error page of nginx names the code at the bottom. On a device on your Tailscale it also names the cause and has a link to the panel.

**502** means nginx gets no answer from what is behind it:
- **PHP site**: PHP-FPM for that version is not running, or the version is not installed. Check the **Apps** and **Runtimes** menus.
- **Proxy site**: no app answers on that port. Go, Python, and Next.js projects from Quick install are run from **Workers and cron**; containers from the **Docker** page.
- **Apache site**: Apache is not running. Check the **Apps** menu.

**500** means the app itself failed. The cause is in the site's **Log** tab: choose **App** (Laravel: `storage/logs/laravel.log`) or **PHP**. For Go, Python and Next.js, open the worker's log under **Workers and cron**.

**403** usually means the folder has no `index.php` or `index.html` yet, you are opening the site from outside the private network, an IP limit in the **Access** tab refuses you, or the WAF blocks the request. To find out which, look up the request number on that page under **WAF > Summary**. When the reason is **Blocked automatically**, let the address in under **WAF > Block list > Manage**.

**503** means the site is paused, or its maintenance mode is on. See the **Websites** menu. When only its public address does this, emergency mode is on: press **Open again** under **WAF > Summary**. When only an API, a webhook or a search engine gets the 503, **Under attack** is on: add the address to **Excluded addresses** on the **Public** tab of the site, or turn the mode off.

## A new public address does not open yet
Look at the **Public** tab of the site. **Waiting for Cloudflare** means that the address has not been announced to the internet yet; wait up to 15 minutes without turning it off. When the panel says it is open but your browser still cannot find it, that browser opened it too early. Try another device, or wait a few minutes.

## A site is broken or its data was deleted
Take it back from a backup: **Backups**, **Restore from backup**, then tick only that site and its database. The current version is kept first, so you can undo this. See "Taking one site or database back" in the chapter Backups.

## An action failed or seems stuck
Open **Jobs** in the top bar and click its row: the reason and the full log are there. **Queued** means another job is running; just wait. Installs are safe to repeat.

## Cannot log in to Adminer
Choose the right system (MySQL for MariaDB and MySQL, PostgreSQL for Postgres), enter the server `127.0.0.1:<port>`, and use the project credentials from the Databases menu. The ports are MariaDB 3306, MySQL 3307, PostgreSQL 5432.

## A Laravel app does not connect to the database
Match `DB_PORT` in `.env` to the engine: 3306 for MariaDB, 3307 for MySQL. After changing `.env`, run `php artisan config:clear`.

## Forgot password or lost the 2FA device
Use one recovery code when logging in. If you have none, run `~/MacPanel/server/panel/panel user 2fa off <name>` in Terminal on the Mac, log in with your password, then turn 2FA on again in **My profile**. The password can be changed with `~/MacPanel/server/panel/panel user passwd <name>`; this also unlocks an account that was locked after too many wrong attempts. Otherwise the lock clears itself after 15 minutes.

## A new account cannot open the menus
An account with a temporary password can only change its password first. Once it is changed, all menus open. If the temporary password is lost, an admin can reset it from the Users menu.

## The database root password was changed but an app fails to connect
Only clients that use the root account are affected. Update the connection in that client. Projects use their own user and are unchanged.

## The panel cannot sign in to a database
Its administrator password may have been changed outside the panel. Open **Databases**, the **Slow queries** card, choose the engine, enter the current password, and press **Try and save**. From Terminal: `macpanel db login mariadb` (also `mysql`, `pgsql`). The password on the server does not change.

## Disk full
**System > Disk space** shows the largest folders, including the Docker VM, and what is safe to clean with **Review cleanup**. Old backups are cleaned up from the Backups page. In the disk cleaner, the **Dangling Docker images and old build cache** entry only removes untagged images and build cache older than 7 days (Docker must be running); app images, volumes, and data are not touched.

## Apps lose internet while the proxy is on
Open **System > Proxy**. If it says the internet is on hold, strict mode is holding traffic because the connection does not answer: reconnect, choose another connection, or turn the **Proxy** switch off. If the panel cannot be opened and the **All apps** coverage is on, run this in Terminal on the Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`.

## The Mac is unreachable after a restart
The panel, sites, and databases start only after you log in at the Mac's screen, not when it powers on. With FileVault on, the disk is still locked as well. Until it is unlocked, Tailscale does not run.

**FileVault on, macOS 26 or later.** The disk can be unlocked over SSH when **Remote Login** is on and the Mac has a network connection:

1. Use a device on the same home network. If you are away, first sign in to another device at home that you can reach. The Tailscale address and name of this Mac do not work yet.
2. Run `ssh <account>@<home IP of the Mac>` and enter the password of the Mac account. At this stage only the password is accepted, even if SSH on your Mac normally accepts keys only.
3. The connection drops briefly because the disk is being unlocked. After that SSH works as usual, and so does Tailscale installed with `macpanel tailscale install`.
4. Connect to the Mac with **Screen Sharing** and log in at its screen. Only now do the panel, sites, and databases start.

Prepare this and try it once while you are still near the Mac:

- Turn on **Remote Login** and **Screen Sharing** in **System Settings > General > Sharing**.
- Give the Mac a fixed home IP in your router. Write down that IP and the account name.
- Restart the Mac, then follow the steps above from another device. If it does not work, you can still log in at the screen itself.

Apple explains this in `man apple_ssh_and_filevault` and [Managing FileVault in macOS](https://support.apple.com/en-gb/guide/security/sec8447f5049/web).

**FileVault on, macOS before 26.** The disk can only be unlocked at the Mac's screen. Do not restart the Mac while you are away from it.

**Without FileVault.** SSH and Tailscale installed with `macpanel tailscale install` run as soon as the Mac starts. The panel keeps waiting for the login at the screen, which you can do through **Screen Sharing**.

## An agent or script gets 401/403 from the API
Check the token with `panelctl whoami`. 401: the token is wrong, expired, or revoked (create a new one in Settings). 403 "this action needs a 'full' level token": the action requires a `full` token. 403 "not available through an API token": that route is intentionally closed to tokens.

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

# Docker

Docker is optional and uses no resources until it is installed and started. The panel uses **Colima**: a lightweight virtual machine with no GUI app, running in the background through launchd.

## Installing and starting
1. Open the **Apps** menu, find **Docker (Colima)**, then **Install**. The panel installs Colima, the Docker CLI, and the Compose plugin through Homebrew (requires internet).
2. Click **Start**. The first start downloads the VM image and can take a few minutes.
3. The **Docker** menu opens with the tabs Apps (catalog), Containers, Compose projects, and Images.

The virtual machine is limited to 2 CPUs, 4 GB RAM, and 40 GB disk. From your computer, **only the wwwroot folder** is shared with the VM, not your whole home folder. Uninstalling Docker deletes the VM. Containers, images, and volumes are kept and used again if Docker is reinstalled; the result names their folder in case you want to delete it yourself.

## Containers
The **Containers** tab shows the name, image, status and uptime, ports, and CPU and RAM usage. You can start, stop, restart, view logs, and delete containers. Deleting requires re-verification and retyping the name. Data in volumes is not deleted when a container is deleted.

## Compose projects
Put `compose.yaml` (or `docker-compose.yml`) in a site folder, for example `wwwroot/<name>`. The **Compose projects** tab lists it; **Start** runs `docker compose up -d`, **Stop** runs `down`.

To stay safe, the file is checked before it is run. Only options the panel knows are accepted; among those **rejected** are:
- `privileged` (also in `post_start` and `pre_stop`), `cap_add`, `devices`, `sysctls`, `provider`, and `use_api_socket`;
- `network_mode`, `pid`, or `ipc` that use the host or another container (`service:<name>` in the same file is fine);
- `security_opt` other than `no-new-privileges`;
- mounts, `env_file`, `secrets`, `configs`, and build folders outside wwwroot, or ones that include `docker.sock`;
- ports that are not bound to `127.0.0.1`. Write `"127.0.0.1:8080:80"`, not `"8080:80"` or `"80"`.

To open a container app over HTTPS, create a **Proxy** site to that port in the Websites menu.

## Images
The **Images** tab: pull images (lowercase name, tags may use capitals, e.g. `nginx:1.27`), delete images, and clear images without a name (build leftovers) with **Clean build leftovers**.

## Docker data location

The **Docker data location** card shows which disk holds images, containers, and volumes (the Colima VM data disk) and can move it to **Internal** or to an external disk that is mounted now. The VM boot disk and Colima config stay on the internal disk; Homebrew programs and native databases are never moved.

- Targets come from the disks mounted now. Disks that are not APFS (for example exFAT), read only, or short on space are listed but cannot be chosen, with the reason.
- **Move** (type `move`) runs in the background: Docker is stopped, the data is copied and compared byte by byte, Docker is pointed at the new location, started again, and the containers that were running are checked. If Docker fails to start, the panel switches back to the old location.
- The old location is **not deleted**; it shows up as a backup. Remove it with **Delete backup** (type `delete`) once Docker works. While a backup exists, the next move is refused.
- Data on an external disk: the disk must be connected before Docker starts and must not be unplugged while Docker runs. If that disk is not mounted, **Start Docker** (and `macpanel service start|restart docker`) refuses with a message naming the disk; autostart at login waits and retries every 30 seconds until the disk is mounted. The first time, macOS shows a *Removable Volumes* permission dialog for colima on the Mac's screen; click Allow (or System Settings > Privacy & Security > Files & Folders). Without it Docker stalls while reading the disk, with no error message.
- From Terminal: `macpanel docker location status|move <internal|/Volumes/name>|forget-backup`.

## Stopping Docker

On the Docker page, **Stop Docker** sits in the status row (right of the version and container chips). Its dialog lists the running containers that will stop. Start and stop run as background jobs (booting the VM can take 1 to 5 minutes), so they are not cut off by the request time limit; progress shows under **Jobs** in the top bar.

When you press **Stop** or **Restart** on Docker in the Apps page, the dialog lists what stops with it: how many containers are running, which Compose projects or standalone containers they belong to, and the nginx sites that depend on them. The list is paged (5 rows) so the dialog does not grow tall. It is read-only, so if it cannot be read you can still continue with the stop.

Once Docker is stopped, sites running inside it answer with an error (502) until Docker is started again. The panel recognizes them through the loopback ports in the project's compose file and raises a **"<site> is waiting for Docker"** warning (not a site failure) linking to the Docker page. A site that fails while Docker is running still raises an important alert. Containers with an automatic restart policy (`unless-stopped`) come back on their own when Docker starts.

## What is deliberately missing
- Running `docker run` with free-form arguments, and a shell inside containers. Access to Docker is equivalent to administrator access in the VM, so the panel only offers the restricted actions above.
- Installing, creating, or deleting volumes and networks from the panel.

## Apps (catalog)

The **Apps** tab is a catalog of ready-to-install Docker apps, similar to an app store in a hosting panel. The list is a table with a search box, a single-row category tab strip (monitoring, database, developer, productivity, network, storage, and the **Installed** tab; the tabs can be scrolled sideways), and pages (8 apps per page). Search also matches categories. Each row shows an estimated RAM figure from the manifest (an estimate, not a measured size) so you know before installing; on a Mac with limited RAM, not every app should run at the same time.

**Nothing runs until you press Install.** The catalog is only a list; installing is a separate action.

### Built-in catalog contents (curated)

| Category | Apps |
|---|---|
| Monitoring | Uptime Kuma |
| Database | pgAdmin, phpMyAdmin, Redis Insight |
| Developer | Gitea, Mailpit |
| Storage | RustFS (local S3) |
| Productivity | Vaultwarden, n8n |
| Network | AdGuard Home |

ScopeWeaver is in the catalog too. It is built from source, not from a ready-made image.

The apps in the table use ready-made images. All apps have ports only on `127.0.0.1` and an `https://<name>.lab` site that is reachable only through Tailscale. Passwords and keys are generated randomly at install time and written to the app's `.env` (mode 600). App-specific notes (first login, extra ports) appear in the Install dialog and on the card once it is running.

Deliberately **not** included: apps that need Docker socket access (e.g. Portainer, Dozzle) because that is equivalent to root access; the panel's security policy rejects mounting `docker.sock`. The container list and logs are already in the Containers tab. MinIO is also absent because its official image has been discontinued by its maker; RustFS is used as the replacement.

### Install and remove

- **Install**: choose a version from the closed list in the manifest (versions are pinned, not `latest`), then the panel prepares the compose file and `.env`, downloads the image, starts the container, creates the nginx site, and tests that the app responds. If the network interrupts a download, the panel retries automatically. Installation runs in the background: it is safe to close or reload the page, and progress is visible in the job tray (bottom right corner) and in the **Activity** menu (see the Background jobs section in the Account and security chapter). Source-based apps (e.g. ScopeWeaver) fetch a release from GitHub and build it; that can take 10 to 20 minutes and about 3 GB.
- **Remove**: the container and site are deleted, but the data, `.env`, and volumes are **kept** so it can be installed again quickly. Tick **Also delete all data** (you must retype the app id) to delete the volumes, image, and folder permanently.
- **Update**: when there is a new release, the app appears on the **Updates** page, under the **Apps** filter. See Updating apps below.
- An app that has stopped has a **Start** button. One that was removed with its data kept has a **Delete data** button.
- API keys (for example the 9Router key) are filled in yourself in the app's `.env` file, not through the panel. For ScopeWeaver, also fill in the model name (`SCOPEWEAVER_LLM_MODEL`). After filling them in, restart from the Compose projects tab.
- Only install security apps such as ScopeWeaver to test your own systems or ones you have written permission for.

### Updating apps

The **Updates** page offers new releases of the installed catalog apps, under the **Apps** filter. For ScopeWeaver the version is read from its releases on GitHub; changes that are not released yet are not offered. For apps that use a ready-made image, the version follows the catalog, so a new one shows up after MacPanel itself is updated.

While Docker is off, the button says **Start Docker**. Once Docker runs, **Upgrade** appears in the same place. Docker stays on after the update; turn it off again on the **Docker** page when you do not use it.

1. The new version is built or downloaded first, while the old one keeps running.
2. The app stops for a moment and its data is copied to `backup/docker-update` in the MacPanel folder. The last two copies of each app are kept.
3. The new version starts and is tested. If it does not answer, the code, image and data of the old version come back as they were.

`.env` is not changed. Changes you made yourself to the compose file or Dockerfile that came with the app are not carried over to the new version, and neither are programs that were installed inside the container. If the Mac goes down during an update, run it again: the old version is put back first. The copy is on the same disk, so you still need ordinary backups. Apps from extra catalog sources are only shown, without a button, because you have to review their content first.

### Extra catalog sources

You can add a Git repo containing other apps (the **Extra catalog sources** card below the list). Each app is two files: `<id>.json` (name, description, category, port, tag list, `.env` variables) and `<id>.compose.yml` (uses `{tag}` and `{port}`). Because the content comes from a third party, the rules are strict:

- The address must be `https`, with no username or password, and not a raw IP.
- Only the **image** type (no code to build and no patches). Built-in apps cannot be overridden.
- The folder and site are forced to equal the id, ports 1024 to 65535, variable names are restricted, and file sizes are limited. Entries that violate these are rejected and the reason is shown.
- The app is marked **Unverified**. Before installing, the dialog shows the image, ports, volumes, and `.env` variable names, and you must tick an agreement. The panel's security policy is still checked at install time (ports only on `127.0.0.1`, no privileged, no `docker.sock`), and catalog apps may only use their own folder, volumes, and networks.
- Removing a source does not touch apps already installed from it.

Trust only repos you know or have read. Images referenced by a manifest still come from public registries.

From Terminal: `macpanel docker app list|versions|inspect|install|remove|source`.

## Troubleshooting

- **Docker is not running after the Mac restarts**: the **Start automatically** switch on the Docker page controls whether Docker (the Colima VM, 4 GB RAM) comes up by itself after you log in on the Mac. By default it is **Off** so RAM is not used unnecessarily. Turn it on if you run containers that must always be up. This setting does not start or stop Docker right now, and it asks for re-verification. From Terminal: `macpanel service autostart docker on|off|status`.
- **Docker is not running**: press **Start Docker** on the Docker page (the first start can take a few minutes); logs are in the Apps menu and at `~/Library/Logs/colima.log`.
- **Compose rejected by policy**: the message names the service and the offending line; change the file according to the list above.
- **VM disk full**: on the Images tab, delete images you no longer use with **Remove** on their row. **Clean build leftovers** only clears images without a name. Old build cache is cleared under **System > Disk space**.

# Proxy and Cloudflare WARP

The **System > Proxy** tab sets how apps on the Mac reach the internet: directly, or through the connection you choose (a Trojan/VLESS-style account or subscription, Tor, Cloudflare WARP, or a custom proxy). The sites you visit then see that connection's IP. This is **not anonymity**: whoever runs that connection can still see the traffic.

## Cards in the panel

- **Status**: "Going out through: ..." or "Direct, no proxy", the last measured exit IP (masked; results older than 15 minutes are not shown), one **Proxy** switch, a choice of which apps are covered, and **Check IP**.
- **Connections**: every connection you have. One is chosen. Each connection's buttons, test results and settings are under **Details**.
- **Protection**: strict mode and WebRTC in the browser, plus one line with the state of encrypted DNS and a link to the DNS tab.

### Two coverages: some apps or all apps

Below the switch there is one choice, **Apps that go through the proxy**. Choosing alone changes nothing yet.

| | Apps that follow the macOS proxy | All apps |
|---|---|---|
| Covered | Usually Chrome, Safari and Mac apps | Also terminal tools, Go/Node, and apps with their own settings |
| Not covered | Terminal tools, UDP, video calls | Tailscale, the home network, `.lab` sites (direct on purpose) |
| UDP to the internet | Stays direct | Goes through the connection when it is proven to carry it, otherwise closed |
| Setup | None | Once, with the Mac login password |

Only one coverage applies. When **All apps** is on, it decides. Turning the **Proxy** switch off turns both off. See "All apps" below.

### macOS system proxy

With the first coverage, the switch points apps that follow the macOS proxy settings (generally Chrome, Safari, and other Chromium browsers) at the chosen connection. **Off by default.** Local addresses, the home network, Tailscale, and `.lab` domains are excluded (bypassed) so the panel and local sites stay reachable. Your previous proxy settings (including an office proxy) are saved and restored exactly when you turn it off.

The switch is locked while no connection is chosen, or while the chosen connection is not connected.

### Check IP

Compares the IP that outside sites see without the proxy and through the chosen connection. Addresses are partially masked. For WARP the result is "changes your IP" only if the IPs differ and WARP is actually active. **The IP without a proxy is not necessarily your home IP**: if the router uses its own VPN, that is what gets measured. You can run it before turning the system proxy on; while the switch is off, apps still go out directly.

### Who follows the system proxy

The system proxy applies only to web traffic (TCP) from apps that choose to follow it. Command-line tools (`curl`, `git`, `brew`, `npm`), Go/Node programs, apps with their own proxy settings (for example Firefox when its proxy is set inside Firefox), and UDP traffic (WebRTC, games, remote desktop) do **not** follow it. Because WebRTC does not follow it, sites such as whoer.net may still show the IP you have without a proxy; see "WebRTC in the browser" below.

## Connections: account or subscription, Tor, WARP, custom proxy

Each connection provides just one local port on `127.0.0.1`. Add one with **Add connection**.

| Connection | Cost | Notes |
|---|---|---|
| Account or subscription | From your provider | Trojan, VLESS (including Reality), VMess, Shadowsocks, Hysteria2. Paste links, a subscription URL or Clash YAML. Uses `mihomo` from Homebrew. |
| Tor | Free | Installed through Homebrew. Slow, the IP changes, many sites block Tor exits, and security scans through Tor can be detected as attacks. It is "ready" only after bootstrap reaches 100%. |
| Cloudflare WARP | Free | Cloudflare's app, installed on the Mac. Listed only when it is installed. |
| Custom proxy | From you | HTTP, HTTPS, or SOCKS5, optionally with a login. |

Free public proxies are deliberately not provided: their operators can see your traffic, and many are set up to snoop on or inject content.

- **Choosing:** press **Choose** on a connection that is already connected. While the proxy is on, the new connection is tested first. If it does not reach the internet, the old one stays in use. A connection that is in use cannot be stopped or removed.
- **One state per connection:** **Ready** means connected and available to choose. **Chosen** means it will be used once the system proxy is turned on. **In use** means traffic is really going through it right now. **IP unchanged** means its exit IP is the same as without a proxy, so the connection does not change your IP; Status says so too. One cause can be a VPN on the router that exits through the same server. The panel only knows that the two IPs are equal, not why. The comparison uses full addresses on the Mac; only part of them is shown.
- **Test:** exits through that connection and compares with the direct IP (masked). For Tor it is also verified through `check.torproject.org`. If the result is "same", that connection does not change the visible IP.
- **Custom proxy with a login:** the login is stored in a file with permission 600 and used by a local forwarder (`gost`, installed through Homebrew). The login does not appear in process arguments, in the registry, in the status sent to the panel, or in Docker containers.
- All the panel can prove is the connection's exit IP; it cannot inspect the content of app traffic.

### Names and changes

When you add a connection, **Name** is filled from the account you pasted. If it is empty, the panel uses the subscription's name, or the type and masked address. The name is only for display: the id, port and chosen connection do not change when you rename it.

**Edit** under **Details** changes the name or the settings:

- **Accounts or subscription:** paste a new link, subscription URL or YAML. The field is always empty because what is stored is never sent to the browser; leave it empty to keep it.
- **Custom proxy:** scheme, address, port and login. If you change the address, the login must be entered again or removed, so the old login is never sent to a new address.
- **Tor:** name only. WARP cannot be renamed.

New settings are **tested first** while the old ones keep running. If they do not answer, nothing changes. The system proxy is not turned off during this, so apps do not go out without a proxy.

### Removing a connection

Every connection can be removed from its **Details**, including the chosen one.

- While the proxy is going through that connection, removal is **refused**, because apps would suddenly go out without a proxy. The dialog offers to turn the proxy off first.
- After the chosen connection is removed, **no** connection is chosen. The panel does not pick another one for you.
- A **VPS over SSH** from an older version is shown as "No longer supported". It is never started and can only be removed; its old LaunchAgent is removed with it. Keys in `~/.ssh` and the account on the VPS are not touched.
- Account or subscription: its accounts, passwords and subscription URL are deleted from the Mac as well and cannot be restored.
- WARP: removing it uninstalls the Cloudflare app from the Mac; see "Installing and removing WARP" below.

## Account or subscription (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Choose **Add connection**, type **Accounts or subscription**, then paste one of these:

- **Account links**, one per line: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` or `hy2://`.
- **One subscription URL.** The answer may be Clash YAML, a list of links, or a base64 list of links.
- **Clash YAML**, the whole file or just the `proxies:` part.

The panel saves it, starts it and tests the servers. One paste becomes **one connection**, however many servers it has. If the `mihomo` package is missing, the connection is still saved and **Details** offers to install it.

**Servers inside a connection.** One connection can hold several servers, and only one is used at a time. A connection with one server just shows its name, type, masked address and delay. With several, **Details** shows "Servers in this connection":

- **Automatic** uses the fastest one and moves on by itself if that server dies.
- **Use this server** locks one server (**Manual**). The panel does not move on by itself; **Back to automatic** undoes it. Changing the server only drops connections going through this connection.
- **Test delay of all servers** measures again. Search and type filters appear when there are more than 10 servers.
- Servers can be renamed. In a pasted account, servers can also be added (saved only if they answer) or removed. The provider manages the server list of a subscription, so only names can be changed there.

**Subscriptions.** **Update subscription** downloads the latest list; the panel does not update it by itself. The old list stays in use if the download fails or comes back empty. Traffic and expiry are shown when the provider sends them.

**Certificates.** Server certificates are always checked. If an account asks for the opposite (`allowInsecure`, `skip-cert-verify`), the panel stops and asks first. For a server with a self-signed certificate, include its fingerprint (SHA-256, 64 hexadecimal digits): `fingerprint` in YAML, `pcs=` in Trojan/VLESS links, or `pinSHA256=` in Hysteria2 links. With a fingerprint, only that certificate is accepted.

**Only the server list is taken from a subscription**, with known fields. Rules, DNS, TUN, scripts and other settings are ignored. Servers pointing at this Mac are refused; private network or Tailscale addresses are only accepted from accounts you paste yourself. Subscriptions must use https unless you agree to http. The limits are 600 servers and 5 MB.

**Secrets.** Accounts and subscription URLs are stored in files with permission 600, are not shown again, and do not appear in process arguments, logs or the activity record. The panel only shows the server name, type and masked address.

**If it cannot connect**, the reason is shown on the connection. Some protocols do not say that the password is wrong: the server just drops the connection, and the panel reports exactly that. A failed test older than 30 seconds is repeated by itself when the status is read, so one brief hiccup (for example right after the Mac restarts) does not stick.

The account provider can see which sites you visit. With the system proxy only web traffic (TCP) goes through; UDP is included in the **All apps** coverage when the server carries it.

## Cloudflare WARP

WARP's mode, proxy address, connect, disconnect and remove are under **Details** on the Cloudflare WARP row. The Cloudflare IP is shared and often recognized as WARP.

### WARP mode

WARP has two ways of working. **Full tunnel** mode takes over the routes and DNS of the entire computer. If the computer also uses Tailscale, the two collide: Tailscale loses UDP and goes offline, so remote access over the Tailscale address is cut as well. **Proxy** mode only creates a tunnel for apps that are pointed at a local SOCKS5 proxy, without touching system routes or DNS, so Tailscale stays normal.

| Mode in Details | What goes through WARP | How to turn it on |
| --- | --- | --- |
| Full | TCP and UDP, all apps | **Open All apps**, then turn it on in the Status card |
| Proxy | TCP only, apps that follow the proxy | **Apply mode** |
| DNS only (DoH, DoT) | DNS queries only, your IP is not hidden | **Apply mode** |

`macpanel warp mode` only accepts `proxy`, `doh`, and `dot`; full tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) are **refused** there. If Full mode is turned on directly from the WARP app, the Status card says that all apps go through WARP, the **Proxy** switch stays off, and Strict mode does not guard it. Only the **All apps** coverage uses the full tunnel: it excludes the Tailscale servers first and restores the mode by itself.

### Installing and removing WARP

If WARP is not installed, choose **Add connection**, type **Cloudflare WARP**. The panel downloads Cloudflare's official package through Homebrew (checksum verified), checks that its signature is from Cloudflare, installs it with the macOS installer, registers, and sets **Proxy** mode. WARP is deliberately **not connected** yet: a fresh install defaults to full tunnel, which cuts Tailscale, so Proxy mode is set first and connecting is a separate step.

- Installation needs your Mac login password **once**. The panel passes it through stdin to one fixed command, does not store or log it, masks it from output, and limits wrong attempts (5 per 10 minutes, shared with the firewall helper).
- Installing WARP registers this Mac with Cloudflare and means you accept its terms of service (`https://www.cloudflare.com/application/terms/`). The same goes for `macpanel warp install`.
- macOS may ask for approval of a network extension in System Settings. You must approve that yourself on screen; the panel cannot do it.
- **Remove** (retype `warp`) disconnects WARP, deletes the registration, then uninstalls the app through Cloudflare's official uninstaller. It is refused while the system proxy is going through WARP. A new registration is created if it is installed again.
- An installation that stopped halfway, for example because the registration failed, is resumed with **Finish installing** under **Details** on the Cloudflare WARP row, or `macpanel warp install` in Terminal. The package is not downloaded again.

## Automatic guard

A system proxy pointing at a dead connection cuts the internet in the apps that follow it. For that reason, while the system proxy is on, a small LaunchAgent checks the chosen connection every few seconds, whatever its type. Hiccups of a few seconds are ignored; the guard only acts when the connection has not served for **45 seconds in a row**: the system proxy is turned off and the previous settings are restored, so apps go out without a proxy. If you do not want that, turn on **Strict mode**.

For an account or subscription, "serving" means the server in use answers a small test through that connection, not just that its local port is open. In Automatic mode other servers are tried first.

The guard keeps running, and once the connection has served steadily for **30 seconds** the system proxy is turned back on automatically (for up to 12 hours; after that, turn it on yourself from the Status card). The automatic restore is canceled if you turn the system proxy off yourself, disconnect WARP while WARP is the chosen connection, or remove the chosen connection.

**All apps** over WARP does not use the system proxy, because WARP's full tunnel has no proxy port. When you move there, the system proxy is turned off without an alert.

While the guard has the proxy off, a warning shows in the alert bell on every page, unless **All apps** is on. For 6 hours after it comes back, the Status card says from when to when the proxy was off. Apps that were open while the proxy was off, browsers above all, may keep using direct connections: close and reopen them. Events are written to `~/Library/Logs/macminiops-warp-guard.log` (events only, no routine lines).

## Strict mode

Off by default. While it is on, the guard does **not** turn off the system proxy when the connection dies. The system proxy keeps pointing at that connection, so apps that follow it lose internet instead of going out without a proxy.

While it is holding traffic, Status says "Internet on hold" with three choices: **Reconnect**, **Choose another connection**, or **Turn the proxy off** (apps then go out without a proxy). The alert bell shows it too. Local addresses, the home network, Tailscale and `.lab` stay direct.

| Event | What happens |
|---|---|
| The connection answers again | Internet comes back by itself |
| The Mac or the guard restarts | The system proxy stays on; traffic is held until the connection is ready |
| Choosing another connection | The new connection is tested first, then the system proxy moves to it. If that fails, it stays on the old one |
| Stopping or removing the connection in use | Refused until the system proxy is turned off |
| Turning off the system proxy | Always possible. Strict mode stays saved for next time |
| Turning off strict mode while holding | The guard soon turns off the system proxy; the panel asks first |

**Not covered** when only the system proxy is used: apps that do not follow the system proxy (terminal tools, UDP, apps with their own proxy settings), and networks that appear after the system proxy was turned on, such as an adapter you just plugged in. To cover the other apps too, use the **All apps** coverage; the same strict mode applies there.

## All apps

Passes the TCP connections of every app on the Mac to the chosen connection. Technically this is a TUN interface run by `mihomo`.

### Setting up and turning on

1. In the Status card choose **All apps**, type your Mac login password, then press **Set up**. The password is used once through `sudo` and is not stored. If this mode was off, it stays off. If you set it up again while it is on, all apps go out without a proxy for about half a minute, then the same connection is turned on again; if that fails, the Status card and the alert bell say so. To read the script first, open **Use Terminal instead**.
2. Turn the **Proxy** switch on. The panel checks the connection for about half a minute, then this mode stays on until you turn it off. Keep the page open meanwhile.
3. If the check fails, or your device can no longer reach the panel, this mode turns itself off within 3 minutes and the network goes back to how it was.

Only after the check passes does this mode turn on again when the Mac restarts. The time limit is enforced by a service on the Mac, so it holds even if the panel, Tailscale or the internet is down.

**Emergency stop**, in Terminal on the Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`. **Remove:** turn the proxy off, open **Limits, and how to stop All apps**, then press **Remove from this Mac** (it asks for the Mac login password once). After an emergency stop the service is loaded again only when the Mac restarts or you set it up again, and this mode stays off until you turn it on again.

### Layered with a VPN on the router

A VPN on the router (for example OpenClash) and All apps are two layers that can be used together:

- **The router layer** covers devices on the home network, following that router's rules. It does not come along when the Mac uses another network.
- **The Mac layer** covers the apps on this Mac, on any network. Sites see the IP of the chosen connection.
- Tailscale and the home network do **not** pass through the Mac layer. Your VPN server is also contacted directly from the Mac, so that goes through the router as usual.
- The panel **cannot check** the router layer. The "IP without a proxy" it measures may already be the router VPN's IP.

### When the connection dies

| Event | Strict mode on | Strict mode off |
|---|---|---|
| The connection does not answer | All apps are held until it recovers | After 45 seconds apps go out without a proxy; it turns back on after recovery |
| The TUN program stops by itself | Blocking routes that are already in place refuse the traffic; it tries again by itself | Apps go out without a proxy right away; it tries again and gives up after three failures |
| The check at turn-on does not finish within 3 minutes | The network goes back to normal | The network goes back to normal |
| Emergency stop, or turning the proxy off | The network goes back to normal | The network goes back to normal |

While traffic is held, Tailscale, the home network and `.lab` are designed to keep working.

**When traffic can still go out without a proxy, also in strict mode:**

- the first seconds of startup, before the service runs;
- connections that were already open before this mode was turned on, until they close;
- apps that bind themselves to Wi-Fi or Ethernet;
- while the root part is being set up again.

While strict mode is off, the panel itself sends one small question to Cloudflare (`1.1.1.1`) outside the proxy, when it is about to block somebody automatically or when you press **Check now**. See "Your home's internet connection" in the chapter Account and security.

### Other limits

- **UDP** (video calls, games) goes through the connection. The panel first tests whether the connection really carries UDP; if not, UDP is refused, not leaked, and the Status card says so. Tor does not carry UDP.
- **IPv6** to the internet is refused, and apps fall back to IPv4. Exception: Cloudflare WARP carries IPv6 itself.
- **Cloudflare WARP** switches to its full tunnel while All apps is on, because its local proxy only carries TCP. The Tailscale servers are excluded first, and if Tailscale still goes offline, turning it on is canceled. Connections between Tailscale devices can go through a relay, so remote screens can feel slower. The mode returns to Proxy when it is turned off. `ping` is answered on the Mac itself, so its delay is not the real one.
- **DNS** lookups by macOS also go through the connection, so the network operator cannot read or redirect them. Turn on **Encrypted DNS** in the DNS tab: automatic DNS from the router is still asked of the router, outside the connection. While Cloudflare WARP is in use, WARP itself handles DNS (through Cloudflare), and the provider you chose is used again afterwards. If the network's DNS answers with substitute `198.18.x.x` addresses (fake-IP from the router), this mode refuses to turn on with that reason.
- **WARP mode.** If another connection is chosen and the WARP app is installed, WARP must be in Proxy mode. Otherwise this mode refuses to turn on, because the two compete for the routes.
- **Docker containers** go out through a process on the Mac, so they should be covered. Prove it by checking the IP from inside a container.
- **Check IP** cannot measure the IP without a proxy while this mode is on.

### What runs as root

The panel and `macpanel` never hold root. Only the scripts in `/Library/MacPanelTun` and the copy of `mihomo` in the same folder run as root, all owned by root and not writable by your account. The copy is accepted only if its SHA-256 fingerprint matches the one written in the script. `brew upgrade` does not change it; when a MacPanel release brings a new version, the panel asks you to set up again.

Your account can only send short requests (try, keep, change, turn off) with a port number and the IP addresses of the VPN server. Accounts, passwords and server names are not sent. Other programs running in your account can send those requests too, so this mode protects against traffic taking the wrong path, not against malware on the Mac.

## WebRTC in the browser

Video calls in a browser (WebRTC) can use UDP directly, outside the system proxy, so a site can read the IP you have without a proxy. The **All apps** coverage closes this path for every browser. The **WebRTC** part of the Protection card only lists installed browsers. Closing this path can make video calls fail or run slower.

| Browser | What you can do |
|---|---|
| Firefox | A switch in the panel. Turns WebRTC off completely through a Firefox policy in your account, without administrator rights. The previous value is saved and restored when you turn it off. Applies after Firefox is reopened. |
| Chrome, Edge | Set it yourself: install Google's **WebRTC Network Limiter** extension, then choose **Use my proxy server (if present)** in every profile. |
| Brave | Set it yourself: `brave://settings/privacy`, **WebRTC IP handling policy**, **Disable non-proxied UDP**. |
| Safari | No official setting was found. Use another browser for sites that must not learn the IP you have without a proxy. |

The panel has no switch for Chrome, Edge and Brave. The rule those browsers must obey can only be set through a device profile with administrator rights, which the panel does not hold.

This closes only one path. Sites can still recognize you by signed-in accounts, cookies, time zone and browser traits.

## Encrypted DNS

Hiding the IP is not enough if DNS still leaks. Ordinary DNS (port 53) is unencrypted, and some network operators **intercept it and redirect it to their own resolver**, even when the computer asks `1.1.1.1`. As a result, checker sites may show the ISP's resolver even though your web IP has changed. WARP's `proxy` mode, for example, resolves site names through the system resolver, so those names get intercepted too.

The **Encrypted DNS** card under **System > DNS** sets up a local chain: the macOS resolver, then dnsmasq, then `dnscrypt-proxy`, which speaks DNS-over-HTTPS to the provider of your choice (Cloudflare, Quad9, or Google). DoH cannot be redirected the way ordinary DNS can.

- **Turning on:** press **Turn on encrypted DNS**, choose a provider, then type your Mac login password. The password is used once for a single `sudo` step (restarting dnsmasq) and is not stored. The panel installs `dnscrypt-proxy` through Homebrew if it is not there yet.
- **Safe against misconfiguration:** system DNS is only changed after the chain is proven to answer and `*.lab` names still resolve. If any stage fails, everything is rolled back and system DNS is not touched.
- **Guard and fallback:** dnsmasq tries DoH first and only falls back to the same provider's ordinary DNS if DoH does not answer (e.g. after the Mac restarts, before login, while the DoH agent is not running yet), so the internet and Tailscale do not drop. If the whole chain stays down for about a minute while the internet works, the original DNS is used **for the time being** and the card shows "On, on hold"; once the chain recovers, DNS is encrypted again by itself. While **All apps** is on, the same provider's ordinary DNS is used through the connection for that time, not the router's DNS. A network that is not ready yet (the Mac just started, the internet is down) changes nothing. While the fallback path or the original DNS is in use, DNS is unencrypted.
- **Turning off:** one button, no password. The DNS of each network service is restored exactly as it was (including "automatic").
- **Test for interception:** compares the resolver that outside sites see through ordinary DNS and through DoH. "Intercepted" means the resolvers differ and the ordinary one does not identify itself as the provider that was asked. If either path does not answer, the result is "cannot conclude", not a guess. While **All apps** is on there is nothing to test, because ordinary DNS is answered through the connection too.

Limits to be aware of: the operator can still see that you are using encrypted DNS, only the names are unreadable; the DoH provider you choose can see the names you look up; and dnsmasq also forwards non-`.lab` names to DoH for devices that use it as DNS over Tailscale. Test sites may show the old resolver for a while because of caching.

## Docker apps (from Terminal)

Docker containers do not follow the system proxy. The Proxy tab has no card for this; if an app is still routed through the panel's proxy, the tab shows a notice with a button to turn that off. Everything else is done with `macpanel warp app status | on | off`, which uses the chosen connection.

- **Catalog apps that support a proxy** (currently ScopeWeaver): `macpanel` writes the address `socks5://host.docker.internal:<port>` into the app's settings and restarts its container. A proxy you set yourself is saved and restored exactly when you turn this off.
- **Other Docker Compose projects:** your compose file is **not modified**. `macpanel` creates an extra file at `~/.config/macminiops/warp-compose/<project>.yaml` with the proxy variables and recreates the running services. Data in volumes is safe; data that exists only inside the container is lost. Turning it off deletes that file and recreates the services from the original file. Projects outside your home folder, or behind a symlink, are rejected.
- Turning it on only works if the chosen connection is serving and **reachable from inside the container**; `macpanel` tests this first.
- After you choose another connection, apps that are already on keep using the old one; turn them off and on again.
- All that is proven is that the setting is in place and the proxy is reachable. Some apps ignore proxy variables.

## From the terminal

```
macpanel warp sysproxy on | off | status     # system proxy through the chosen connection
macpanel warp strict on | off | status       # strict mode
macpanel tun status                          # All apps coverage
macpanel tun setup | remove                  # set up or remove (Mac login password)
macpanel tun script install | remove         # only print the script, to read and then run with sudo
macpanel tun trial                           # turn on for 3 minutes; turns itself off unless kept
macpanel tun keep | off                      # keep it on, or turn it off
macpanel webrtc status                       # installed browsers and what can be set
macpanel webrtc on | off firefox
macpanel warp ip                             # direct IP vs through the chosen connection (masked)
macpanel egress status                       # all connections; active: null = none chosen
macpanel egress add tor | custom ...         # register a connection (not started yet)
macpanel egress add proxy --name <name> < account.yaml              # accounts, subscription URL or Clash YAML from stdin
    [--tls ask|verify|insecure] [--allow-http]               # default ask: stop if an account wants its certificate unchecked
macpanel egress start | stop | remove | use | test <connection>
macpanel egress servers | delay | refresh <connection>            # list servers, test all delays, update the subscription
macpanel egress edit <connection> --name=<name>                   # change the display name
macpanel egress edit <connection> --config-stdin < account.yaml   # replace settings: tested first, old ones stay on failure
macpanel egress server add <connection> < account.txt             # add a server to a pasted account
macpanel egress server rename <connection> <server> <name>
macpanel egress server remove <connection> <server>
macpanel egress pick <connection> <key|server name|auto>
macpanel egress install-tool tor | custom | proxy   # install tor, gost or mihomo through Homebrew
macpanel warp status                         # combined status (JSON)
macpanel warp connect | disconnect
macpanel warp mode proxy                     # proxy | doh | dot; full tunnel modes are refused
macpanel warp install | uninstall [--password-stdin] [--dry-run]
macpanel warp app status                     # Docker apps that support a proxy
macpanel warp app on | off <app|compose-project>
macpanel doh status | on | off | test
```

# Reinstalling MacPanel

This chapter covers three situations: a new Mac, the same Mac after `macpanel uninstall`, and a new Mac with an old backup. Reinstalling is **not** fully automatic: the panel is, its contents and secrets are not. The table shows where the line is.

MacPanel only works on a Mac with Apple Silicon (M1 or newer). Have a phone with an authenticator app ready: the installer offers to create the admin account (password of at least 12 characters), then shows a QR code for 2FA and 10 recovery codes once. Its second question offers PHP, a database, Redis and the runtimes. If you answer `N`, the panel works, but you cannot create PHP sites and databases until you run `macpanel setup stack`.

| Part | Installed by `install.sh` | With one command | By you | In the backup |
|---|---|---|---|---|
| Panel, nginx, certificates, `macpanel` | yes | | | code and nginx files |
| Backup schedule, log rotation | yes | `macpanel setup agents` | | schedule |
| PHP, Redis, Composer, Node, Python, Go | only with `--with recommended` | `macpanel setup stack` | | package list, php.ini, pools |
| MariaDB, MySQL, PostgreSQL | one, with `--with recommended` | `macpanel setup db <engine>` | | dumps of every database |
| Other Homebrew packages | | `macpanel restore packages` | from third-party taps | package list |
| Sites | | **Restore from backup** in the panel | | files (without `node_modules`, `dist`, `.env`) |
| Database passwords, `.env` | | restored together with your `age` key | keep the key safe | only if an `age` public key is set |
| Git deploy key | | | create it again on the site's **Deploy** tab, then paste it into the repository | no |
| VPN accounts in the Proxy tab | | | paste again, or open with the `age` key | only when an `age` public key is set |
| Cloudflare WARP, All apps | | | from the Proxy tab, see "Proxy tab" below | no |
| Workers and cron jobs | | **Restore from backup**, or `macpanel setup workers` after uninstall level 2 | turn on after checking | definitions and scripts |
| Panel accounts | | | create new, or new 2FA | `panel.db`, without the 2FA key |
| `.lab` DNS, certificate trust | files are prepared | | the printed `sudo` commands | |
| Tailscale | | `macpanel tailscale install` | log in | no |
| Docker | | `macpanel app install docker` | | PostgreSQL dumps only, **not volumes** |
| Adminer, Uptime Kuma, the local DNS resolver on port 5354 | | | install by hand | files and LaunchAgents |

## New Mac
1. Open Terminal and paste the line below this list. It checks the Mac, downloads MacPanel to `~/MacPanel/server/panel`, and starts the installer. The panel itself comes finished from the release page, so Go, Node and pnpm are not needed.
2. If Homebrew is missing, you are asked whether to install it. Answer `y`: its official installer asks for your Mac password itself and also installs the Command Line Tools. Then run the "Next steps" commands it prints, so that Terminal finds `brew` and `macpanel`.
3. The installer shows its plan. Nothing is installed before you answer `y`.
4. Answer `y` to the second question if you also want PHP, MariaDB, Redis and the runtimes. Without questions: add ` -- --yes --with recommended --php 8.4 --db pgsql` to the end of the line. Homebrew is still asked about.
5. The installer ends with a check. `OK` is done, `TODO` is for you (the command is printed below it), `FAIL` means the panel cannot be used yet. Run `./install.sh` again at any time; what exists is skipped and your changes are not overwritten.
6. The TODO lines also show in the panel: on the **Start here** card of the **Overview**, and in full in **Settings**, on the **Installation health** card. After doing them, check again there or with `macpanel setup check --lang en`.

The line for step 1:
```
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"
```
If the download stops halfway, paste the same line again. When MacPanel is already installed it changes nothing and points to the Updates page.

### By hand, or built on this Mac
With Homebrew and the Command Line Tools (`xcode-select --install`) in place, you can do the same steps yourself:
```
git clone -b stable https://github.com/RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run
./install.sh
```
`./install.sh --build` builds the panel on this Mac instead of downloading it, and installs Go, Node and pnpm with Homebrew when they are missing. Code that is not exactly a release is always built.

- **"could not be downloaded"**: nothing was changed. Check the internet connection and try again in a few minutes.
- **"was refused"**: the downloaded package did not pass its checks. It is not used and nothing was changed. Please report it.

## Updating MacPanel
The **Updates** page tells you when there is a new version and installs it with the **Update MacPanel** button. From version 0.3.1 or older, or when the panel cannot be opened, install it from Terminal:
```
cd ~/MacPanel/server/panel
git pull --ff-only
./install.sh --yes
```
Sites, databases, accounts and configuration files you changed are left alone. The panel restarts at the end. `CHANGELOG.md` lists what each version changes.

## Same Mac after an uninstall
**Level 1** (panel only): run `./install.sh` from `~/MacPanel/server/panel`. Sites, databases and accounts are still there. The uninstall deleted the 2FA key from the Keychain, so old codes no longer work: run `~/MacPanel/server/panel/panel user 2fa on <name>` for a new key. Turn proxy connections, encrypted DNS and the firewall helper on again from the panel. If backups go to an external disk, choose the location again so that backups also run when the disk is connected.

**Level 2** (apps stopped): the same, then start what you need. The data is still there and is reused, not recreated.
```
macpanel setup db mariadb            # likewise mysql, pgsql
macpanel service start php-8.4       # likewise redis, mailpit
macpanel app install docker          # only puts its LaunchAgent back
macpanel setup workers               # workers and cron jobs saved by the uninstall
```
This level removes port blocks: add them again under **System > Firewall & ports**. Uptime Kuma without Docker and Adminer have no installer in the panel; the Uptime Kuma LaunchAgent is in `config.tar.gz` in the backup.

**Level 3** (everything removed): treat it as a new Mac with a backup. The final backup is in the `macpanel-final-...` folder you chose during the uninstall.

## Proxy tab
The code comes with the panel, but the proxy does **not** turn on by itself: installing a network app and an administrator service needs your password and approval. Do this once in **System > Proxy**:
1. **Cloudflare WARP:** **Add connection**, choose Cloudflare WARP, enter the Mac password. Approve the network extension if macOS asks, then press **Connect WARP**. A new Mac gets a new WARP registration.
2. **VPN accounts** (Trojan, VLESS, and others): **Add connection**, then paste the link or subscription URL. After uninstall levels 1 and 2 the list is still there; just press **Start**.
3. **All apps:** choose the connection, choose **All apps**, enter the Mac password, press **Set up**, then turn on the **Proxy** switch.
4. **Strict mode** and **encrypted DNS** start turned off on a new Mac. Turn them on if you need them.

The panel takes care of excluding the Tailscale servers, testing UDP, and returning WARP to Proxy mode; there is nothing to configure. On a macOS version this MacPanel release does not know yet, **Set up** is refused with the reason: update MacPanel first.

## New Mac with an old backup
The panel brings back sites, databases, workers and cron jobs. You prepare the panel itself, the database engines and the PHP versions the old sites use.
1. Want to keep the old panel accounts and history? Before installing, create the folder `~/.config/macminiops/panel` and copy `panel.db` from the backup into it. Otherwise skip this; a new account is created at the end of the installation.
2. Install as on a new Mac, with the common stack: `./install.sh --yes --with recommended`. If you use the old `panel.db`, create a new 2FA key: `~/MacPanel/server/panel/panel user 2fa on <name>`.
3. Connect the backup disk and install `age`, which opens the `.env` files: `brew install age`. Have the `age` private key ready that you keep outside the old Mac.
4. Open **Backups**, then **Restore from backup**. Choose the backup, paste the key, press **Check backup**. The panel first verifies every file; a damaged or incomplete backup is refused with the reason.
5. Tick the sites, databases, workers and cron jobs you want. Items that cannot be selected yet say why, for example PHP 8.2 is not installed, with a link to the page that installs it. If the backup does not record which site a database belongs to, the panel asks.
6. Press **Show the plan**, read it, then **Restore**. Results are shown per site: succeeded, needs action, or failed at which step and what to do. One failing site does not stop the others. Running it again skips what is finished.
7. Open each site and check it. Then turn on workers and cron jobs one by one under **Workers and cron**, with **Turn on**. They are all restored turned off, so queues and emails do not start by themselves.
8. Tailscale: `macpanel tailscale install --apply`, `tailscale up`, then open **System > DNS**. The IP is new, so DNS for your other devices has to be updated.
9. Trust the new certificates on every device; the old CA is deliberately not in the backup.
10. Finally choose the backup location. Backups of the old Mac in the same folder count towards retention, so move them first if you want to keep them.

### What the panel does while restoring
- **Nothing is overwritten.** Folders, addresses, databases, workers and cron jobs that already exist on this Mac are skipped, also when you run it again. A site or database that is already here is only replaced when you tick it yourself, and the current version is kept first; see "Taking one site or database back" in the chapter Backups.
- **A partial backup** can still be used. Databases that are not in it are named, along with the last backup that has them.
- **The key** is used only during the restore. It is not stored and does not appear in logs or the job history. Without a key, sites are still restored but without `.env`, and marked as such.
- **Databases** are created with their own user, with the old password if it was saved. Otherwise a new password is generated and `.env` is updated; the result says so. Schedules inside a database (EVENT) are turned off too.
- **Packages and build** (Composer, npm, pnpm, uv, pip) run project code as your user. You can turn this step off. Database migrations are never run.
- **A different home folder or domain suffix** is adjusted in `.env`, nginx, workers and cron jobs. The result names the variables that changed.
- **Addresses** use the old nginx settings if they are still valid. If not, the address is registered with standard settings and the result says so. A password-protected site is never registered without its password.

### From the Terminal
```
macpanel restore list                             # backups on every connected disk
macpanel restore check <folder> --key-stdin < age-key.txt
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin < age-key.txt         # plan only
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin --yes < age-key.txt
```

### Still manual
- Other Homebrew packages: `macpanel restore plan <folder>` compares, `macpanel restore packages <folder> --yes` installs their current versions. Mac apps are included only with `--casks`.
- php.ini, my.cnf and other LaunchAgents are in `config.tar.gz`. Unpack it into a separate folder, compare, then copy what you need: `mkdir ~/old && tar -xzf config.tar.gz -C ~/old`.
- Extra folders are in `folders.tar.gz`. Get them with **Browse** on the Backups page, or `tar -xzf folders.tar.gz -C ~/old`.
- Proxy connections are in the encrypted archive. Docker volumes are not in the backup.
- Backups made by an older MacPanel have no workers, cron jobs or package list. The restore page says what is missing; the rest can still be restored.

## Test your backup before you need it
The **Restore test** (chapter Backups) restores a backup into a temporary place at regular intervals. Also run **Check backup** now and then while the old Mac still works, so gaps in the backup show up before you need it. Restoring onto another Mac and restoring sites served by Apache have not been tested on a real machine yet. Keep the old Mac and its backup until you have checked every site and database.
