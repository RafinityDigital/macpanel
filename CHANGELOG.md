# Changelog

What changed for people who use the panel, newest version first.

## 1.18.0 (2 January 2027)

Existing operator accounts get the role **Manager**, with the same rights, sites and databases as before.

If the panel goes back to the previous version, rights and disabled roles are unknown to it: accounts with a role of your own become full operators of the sites that were picked for them, and accounts whose role is disabled can sign in again. Disable the accounts themselves first if that must not happen.

### New
- **You can make your own roles.** On the **Users** page, tab **Roles**, turn on what a role may do: view sites, deploy, config, `.env`, test copies, webhooks, the queue, database backups, database passwords, and the sign-in history. Start empty or copy a role; **Manager** and **Deploy** are included as examples. Sites and databases are still chosen per account.
- A role can be disabled: all its accounts are signed out at once and cannot sign in until the role is enabled again.
- Each account only sees the menus, tabs, and buttons that are part of its role.
- When you choose sites for an account, sites that are not isolated are marked, because their code can read other files on this Mac.

### Security
- **Read-only accounts no longer see the sign-ins of other accounts**, in Activity and in alerts. Names that were mistyped at sign-in are hidden too, because such a name can be a password. API tokens below `full` follow the same rule.
- **General settings of a site ask for your password again when the type, folder or port changes.** With an API token that change needs `full`. Other settings work as before.

### Fixed
- **All forms explain mistakes in the same way.** A field with a wrong value gets a red border with the reason right below it, in the language of the panel, and the cursor moves there. A button that cannot be pressed yet says what is missing. What the server answers about one field, such as a name that is taken, is shown at that field.
- Fields in a dialog no longer move when a scrollbar appears or a password is shown.
- The limit for slow queries is checked before it is saved, and a wrong Mac password in **All apps** is shown at its field.

## 1.17.1 (2 January 2027)

These fixes matter when you gave somebody an operator account. With only an admin account, nothing changes. After the update, have a look at the folder and the domains of the sites that an operator manages: what was changed before is not put back.

### Security
- **An operator could point their site at the folder of another project and open its `.env`, log and deploys.** The type, the folder and the port of a site, and domains outside the local suffix, can now only be changed by an admin. This holds in General settings, in the nginx config and when an older version is restored. What an admin set up keeps working.
- **An operator could copy a database that was not picked for them, through the database name in `.env`.** Copying data into a test copy, copying it again and restoring a database now only work for databases that an admin picked on the **Users** page. If an operator needs this and the database is not picked yet, pick it there. Deploys with migrations still run when the account in `.env` can open the database itself.
- `panel user role` in Terminal now also revokes the API tokens of that account, as the **Users** page does. `panel token create` refuses operator accounts, and a token for a read-only account is always `read`.

### Fixed
- The check before a site is opened no longer reports an archive that the site itself uses, such as a speech model that a page loads. Dumps, backups and `.env` files are still reported.
- Operators see every installed PHP version, and the **Jobs** menu no longer shows an error for them.
- The webhook card tells read-only accounts who can open it, instead of showing an error.

## 1.17.0 (2 January 2027)

### New
- **Under attack: a site that is flooded with requests can check the browser of every visitor before it opens.** Whoever does not pass never reaches your app, and every visitor is slowed down. It is on for 1 hour, or for 6 hours, 24 hours or until you turn it off, and ends by itself also when the panel is not running. APIs and webhooks can be excluded. While it is on, visitors without JavaScript and search engines cannot open the site. It is on the **Public** tab of a site, and `macpanel public attack` in Terminal.
- **Known bad addresses: networks that are known to be used for crime are refused on all sites.** Choose Spamhaus DROP, CINS Army, or both. Your Mac downloads them once a day and compares by itself, so no address of a visitor is sent anywhere. Your home, Tailscale and the addresses that you allow are never refused. Off at first; it is under **WAF > Block list**, and `macpanel waf lists` in Terminal.
- The bell tells you when Under attack was left on for more than a day, when its check page does not work, and when a list could not be renewed.
- Recent visitors can be allowed for good with one button when a list refused them.

## 1.16.1 (1 January 2027)

### Fixed
- **Updates offered an update for a Docker app while Docker was off, which then failed.** The row now says that Docker is off and has a **Start Docker** button. **Upgrade** appears in the same place once Docker runs.
- The dialog before such an update now says that programs that were installed inside the container are not carried over. Only the data folder and volumes are copied.
- The guide now says how long visitors can wait when the check of form contents hangs: about 2 seconds per request in **Block**, 0.2 seconds in **Log only**.

## 1.16.0 (1 January 2027)

### New
- **What visitors send in forms at a public address is now checked**, with the rules of the OWASP Core Rule Set. At first, what looks like an attack is only logged. Choose **Block** for each site in the **Public** tab; the panel shows beforehand what would be refused. What visitors send is never logged. Anything larger than 128 KB and the contents of uploaded files pass without a check, and a site stays open when the program that checks is down.
- The same card lists what was found, by page and field. **Allow** next to a finding stops that check for this field only, for example for an editor that sends HTML.
- **An address that attacks through forms is blocked automatically too**, after 10 requests in 90 seconds that each bring a new kind of finding. Repeating the same finding does not count, and neither do findings in long texts, so that somebody who writes an article is not blocked.
- A new alert when the program that checks forms has stopped and cannot be started again. It only runs while a site is open to the internet, and uses about 50 MB of memory.
- In Terminal: `macpanel waf body`.

### Changed
- **The log of the visits no longer keeps passwords and keys that stand in an address.** Values such as `token`, `password`, `key`, and `code` are written as `***`, and so is a one-time key in `/reset-password/...`. This holds for new lines; old ones go away with the time that logs are kept. The error log of nginx cannot be changed this way.

### Fixed
- **A new limit for the automatic blocking did not hold at once for visitors who were counted already.** Right after the limit was raised, or after the panel was started again, somebody could still be blocked at 20 although you chose 50. After it was lowered, an attacker was only blocked at the next try. This has been so since 1.14.0.
- The mark for **Not recorded** in the **Uptime** card looked like a stray line. It is now a pale column as high as the others.

## 1.15.0 (31 December 2026)

### New
- **Sites that you open to the internet run isolated.** If such a site is broken into, its code cannot read your private files, other sites, the panel, or the backups. This covers its PHP, app, workers, cron jobs and deploys, and is on from the start when you open a site. Sites that are open already are not changed on their own: turn it on in the **Public** tab, at once or with a 7-day trial. Its limits are in the guide, in the Website chapter.
- The **Isolation** card shows what was refused, and lets you allow one folder or one port. SSH keys, the Keychain, the secrets of the panel and the backups can never be allowed.
- The check before a site is opened also tells you when the site is not isolated, or uses a database administrator account.
- In Terminal: `macpanel isolate`, and `macpanel public on --no-isolate` to open a site without isolation.

### Changed
- When a site that uses PostgreSQL is isolated for the first time, PostgreSQL on this Mac starts to ask for a password for replication. Before, any program on this Mac could copy everything in it. The old settings are kept.

### Fixed
- **Security: a link (symlink) in a branch could make its test copy serve other files on your Mac.** This is dangerous when the branch holds malicious code and the copy has a public address. Now only links to another folder of the same branch are served.
- **Security: while installing packages or building, a test copy could still read other files in your home folder.** Now it can only read the caches and settings of the package managers.
- `macpanel composer run toko install` and `update` in Terminal always failed with "langkah tidak tersedia" (step not available).

## 1.14.1 (30 December 2026)

### Fixed
- **Security: the code of a test copy could get out of its closed box.** In a copy of a PHP site it could read other files of your account, and any copy could make the panel empty a file elsewhere. This mattered when a branch held harmful code. Updating closes it and starts running test copies again once.
- **Security: a test copy could read your SSH keys and Keychain files while it installed packages or was built.** It no longer can. A private package with a `git@...` address therefore cannot be installed in a test copy; use a token. Deploying the site itself does not change.

## 1.14.0 (30 December 2026)

### New
- **Addresses that attack a public site are blocked automatically**, for 1 hour, or 24 hours when it happens again within 7 days. It is on from the start and blocks after 20 signs of an attack within 5 minutes; you can choose 10 or 50. The list, the reasons, and **Unblock** are in **WAF > Block list**. Visits through `.lab` or Tailscale and the addresses you allow are never blocked this way.
- **Your home's internet connection is left out of automatic blocking.** Right before it blocks somebody, the panel asks Cloudflare which address your home has, straight over the home connection even while the panel's proxy carries all apps. Without an attack nobody is asked. The card has a switch, and **Check now** shows the address. In strict mode or behind another VPN the address cannot be checked, and then nobody is left out.
- **Emergency mode** in **WAF > Summary** closes all public addresses at once, in two steps: show a maintenance page, or cut them off completely. The `.lab` addresses and Tailscale stay open. It starts right away, even while a long job is running.
- **WAF > History** shows who was blocked, by which requests, and who changed what. Your phone gets one message when an address is blocked, then at most one summary an hour, without visitor addresses.
- **A site is checked before you open it to the internet**: debug mode, files left behind, the WAF, and the password, with a way to fix each finding.
- **A password for the public address only.** The site keeps opening without it through `.lab`. The password comes along to a clone, a test copy, and a restored site.
- The **Test** button in **WAF > Per site** shows which attacks a site refuses. The samples are harmless and never reach the app.
- When the administrator password of a database was changed outside the panel, enter the current one on the **Slow queries** card, or use `macpanel db login`. The panel tries it before saving it and changes nothing on the server.

### Changed
- A temporary address that Cloudflare has not announced yet is shown as **Waiting for Cloudflare**, which can take a few minutes. Its time limit starts once the address opens.
- Slow queries tell a refused password from missing privileges. For PostgreSQL the panel can grant them.
- The **Public** tab of a site has a card each for checking, opening, and settings, in that order. Settings that share a card, here and on other pages, are kept apart by a line.

### Fixed
- When the administrator password of a database was changed, or MySQL or MariaDB moved to another version, other programs on this Mac could see the new password for a moment in the list of processes.
- Moving MySQL or MariaDB to another version, and restoring it, failed when the administrator password contained a single quote or a backslash.
- A visitor whose browser called itself `panel-probe` was missing from the log of a site.

## 1.13.1 (30 December 2026)

### Fixed
- **The line under the chosen tab was cut off, and at some browser zoom levels it was gone.** This affected the filter tabs on Activity, Security, WAF, Docker, Databases, and other pages in every style, and the page tabs in the styles Repo, Konsol, Terakota, and Laut Malam.

## 1.13.0 (30 December 2026)

### New
- **Install an app that already exists.** **Add site** can now install a Go, Next.js, Python, or other Node project from a folder or a Git repository. The panel recognizes the kind, installs the packages, runs the build, and runs the app at an https address. If it fails, the new worker and site are cleaned up, and your code stays.
- The `.env` settings come from the example file of the project. Secrets of the app itself can be filled in with a random value, and a new database can be created along with it. Migrations are not run for you.
- The Deploy and Branches tabs also work for other Node apps, such as Express and NestJS. There is a migration step for Django, Alembic, and Prisma, which is off until you tick it.
- The slow query log file of MySQL and its archives can be deleted from **Server settings** on the Databases page.

### Changed
- **The command `lab` stops working.** Use `macpanel`, which works the same way. Workers and cron jobs that still call `lab` will fail; the panel names them and the line to change.
- On the Deploy tab, the steps for the Go build, `pip install`, and **Restart the app** are now ticked to begin with. Without them, a deploy only pulls the code and the app does not change.
- **Users** is a table now: role, status, 2FA, and last sign-in each have a column. **Manage** names the effect of every action before you press it.
- **Settings** has five tabs: General, Domains, Notifications, API tokens, and About. Older links still open the same card.
- WAF: the **Block list**, **Recent visitors**, and **Latest events** are tables. A new entry is added with the **Add to the list** button.
- The list of databases shows the size in a column of its own. **Start automatically** of Docker is a switch, and the buttons of a container are the same as on the Apps page.
- **Security**, **WAF**, **Users**, and **Activity** have a group of their own in the sidebar, **Access and security**. The addresses of the pages do not change.
- The collapsed sidebar shows icons only, and the name of a menu item appears when you point at it. The **Collapse** button is always in view, and so is the menu item of the page that is open.
- The guide explains why menu bar notifications do not appear while the screen is shared.

### Fixed
- After a failed deploy is taken back, the panel now waits until the site answers again, and says so when it does not. The job used to end while the app was still starting.

### Security
- The files `.macpanel.json` and `mise.toml` that come with a repository can no longer decide which command the panel runs for a Go, Python, or Next.js app.

## 1.12.0 (30 December 2026)

### New
- **Slow queries.** The Databases page shows which queries take the most time in MariaDB, MySQL and PostgreSQL: their database, total time, number of runs, average, longest, and the rows read. A query that reads far more than it returns gets the mark **May need an index**.
- Numbers and texts inside a query are replaced by `?`, because they can hold customer data. Only admins can see the list; through the API it needs a `full` token.
- MySQL already records them itself. In MariaDB and PostgreSQL the recording only starts after you press the button. PostgreSQL needs one restart, and the panel first names the sites that lose their connection.
- In Terminal: `macpanel db slow mariadb`, also for `mysql` and `pgsql`.

### Changed
- The button **View slow log** is replaced by the **Slow queries** card, so the panel no longer shows the log as it is. `macpanel dbcfg slow` shows the same list. In the API, `GET /api/db/{engine}/slow` replaces `GET /api/dbcfg/{engine}/slow`.
- `slow_query_log` of MySQL in **Server settings** is a switch now: **Write slow queries to a file**. The file holds real data of the people who use your sites, and the panel says so before you save.
- The recording of MariaDB is turned on and off on the **Slow queries** card, without a restart. In Terminal, `macpanel db slow mariadb on` replaces `macpanel dbcfg set mariadb slow_query_log=1`.
- The time limit for slow queries (`long_query_time`) is at least a tenth of a second. With 0, every query is recorded and the log grows fast. A setting that is in use now is not changed.

### Fixed
- After a Cloudflare login in **Settings > Public domain** failed or ran out of time, its old link could still show for a moment, although it no longer worked.

### Security
- The slow query log of MariaDB and MySQL that is in use can now only be read by your macOS account, like its archives since 1.10.0.

## 1.11.1 (30 December 2026)

### Fixed
- **A test copy of a Go, Python, or Next.js site could not be created.** It stopped with "aplikasi di salinan ini tidak menjawab", because MacPanel opened the new address before nginx knew it. For the same reason, a copy of another kind of site could show a warning about HTTP 0 while it worked.
- Two apps that were installed at the same time could get the same port. One of them then did not run, and its address showed the other app. This also happened in older versions.

## 1.11.0 (30 December 2026)

### New
- **Test copies of a Git branch.** The **Branches** tab of a site runs a branch at an address of its own, with a separate folder and database, so that you can try it before you merge it. The site itself does not change. For Laravel, WordPress, other PHP, static sites, Go, Python, and Next.js.
- A copy can start with the data as it is now, or empty.
- **A push updates the copies that exist**, through the same webhook as the site. A push to another branch, a pull request, or a fork never creates a new one.
- Email, payments, and schedules are off in every copy, and its app cannot reach the internet. An admin can turn on outgoing connections for 1 hour, for 8 hours, or until they are turned off.
- An update that fails puts the code and database of the copy back to the previous version.
- An operator can create, update, and remove copies of the sites they manage.
- Alerts mention copies that could not be updated and those that nobody used for 14 days. Copies are never removed on their own.
- In Terminal: `macpanel preview`.

### Changed
- Deleting a site deletes its test copies too. The dialog names each of them.
- The list of sites marks a copy with **Copy** and has a filter that shows only those.

### Known limits
- Apache sites and sites with more than one database cannot have copies yet. A database on another server or larger than 4 GB is not copied: such a copy starts empty.
- At most 5 copies per site and 10 per Mac. Copies are not part of a backup.

## 1.10.1 (30 December 2026)

### Changed
- **Cloning no longer takes along live keys of outside services.** Keys for email, payments, cloud storage, SMS, WhatsApp, and push messages are emptied in the `.env` of the copy, and in files such as `.env.production`. Until now, trying out a copy could send email to real customers or bill them. `APP_KEY`, ordinary settings, and email that goes to this Mac do not change.
- The clone dialog says so before you press the button. The result shows the names of the keys that were emptied and of those you have to check yourself, with a link to the **.env** tab of the copy.
- Schedules inside a MariaDB or MySQL database (EVENT) are created switched off in the copy.

### Fixed
- The **Log** and **Traffic** tabs and the uptime record of a site can still be opened while the site is paused. The panel used to answer that the site did not exist.

### Known limits
- Email and payment plugins of WordPress still work in the copy, because their keys are in the database. The panel warns about it, and the guide on websites has the steps to turn them off.
- Copies made before this version are not changed. If you still use one, empty its keys yourself on the **.env** tab.

## 1.10.0 (29 December 2026)

### New
- **MacPanel in the menu bar.** A small icon at the top right of the Mac's screen shows whether everything is running, without opening a browser. Its menu has the alerts, your sites, MacPanel updates, memory, disk and the last backup, and each row opens its page in the panel.
- When the panel does not respond, the menu offers **Restart MacPanel**, the log and the troubleshooting guide. It cannot start or stop services or sites.
- **Notifications on this Mac**, off until you turn them on in the menu: one message when a problem appears and one when it is over.
- A new installation brings the icon; `./install.sh --no-menubar` leaves it out. If you already have MacPanel, the Overview page offers it once, and nothing is installed until you press **Install**. After that, the Apps page has the buttons to install and remove it.
- **The command `macpanel`.** Without anything after it, it shows the version, whether the panel runs and the problems there are. `macpanel open`, `macpanel restart` and `macpanel logs` do what they say.
- `macpanel update` shows the new version, asks, and installs it the same way as the button in the panel. `--check` only looks and `--yes` does not ask.
- In Terminal: `macpanel app install menubar` and `macpanel app remove menubar`.

### Changed
- `macpanel` is now the name of the command that was called `lab`. Every command works under both names, such as `macpanel site list`. `lab` goes away in version 1.13.0, and says so when you type it.
- Help texts and errors name the command you typed.
- `lab` without anything after it shows the status instead of an error.
- `macpanel uninstall` removes the menu bar app together with the panel.
- The panel, its messages, the guide and the services in the background use the new name. The update moves the services one by one. One that does not start under the new name goes back to its old settings and keeps running, and what you turned off stays off.
- **Workers that still call `lab`.** The Workers and cron page names your workers and cron jobs that use the old name, with the line. MacPanel never changes them for you.

### Security
- The slow query log of MariaDB and MySQL is now only for admins and tokens with the scope `full`. Read-only accounts and `read` tokens could open it too, although it holds whole queries with their values. Only your macOS account can read the archives of that log.
- The icon reads its data from a socket that only your macOS account can open. It only reads, and it holds no password, token or `.env` content. `SECURITY.md` says what is in it.
- The menu bar app is part of the package of a release. Its version and signature are checked before it is used, and another app named MacPanel in your Applications folder is never replaced.

## 1.9.1 (29 December 2026)

### New
- **Always use https.** The Public tab of a site has this switch, and it is on for every site. Turning it off allows `http://` as well, for a tool that cannot use https; the panel first says what that means and asks for your password. In Terminal: `lab public https`.

### Fixed
- An app that a site forwards to is now told that its visitor uses https when the site is opened through its public address. Some of these apps were told http and could make links that start with `http://`.
- The **Log** tab of a site said that there was no access log until its settings had been saved in the panel, although the visits were recorded. It now shows them for every site, without the panel's own checks. Visits and errors at the public address are in it too.

### Security
- A site that is open to the internet at a permanent address could be opened over `http://`. A password typed there was not encrypted between the visitor and Cloudflare. Those visitors are now sent to `https://` at the same address, before the site or its password page is shown. Sites that are already open get this with the update; their addresses do not change.

## 1.9.0 (29 December 2026)

### New
- **Install with one line.** On a Mac with Apple Silicon, paste `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"` in Terminal. It checks the Mac, offers to install Homebrew when it is missing, downloads MacPanel and starts the installer, which shows its plan and asks before it installs anything.
- **The panel comes finished.** A release is downloaded from its page on GitHub instead of being built on your Mac, so Go, Node and pnpm are no longer needed. `./install.sh --build` still builds it there.
- Each package has the licenses of everything in it in `THIRD-PARTY.txt`.

### Changed
- **Update MacPanel** uses the finished build too, from the first update after this version. When it is not on the release page yet or the download fails, the new version is built on your Mac if Go, Node and pnpm are installed. Otherwise the update stops and asks you to try again in a few minutes. The current panel is not changed.
- An update needs 1 GB of free space instead of 3 GB, unless it has to be built on your Mac.
- `./install.sh --dry-run` says where the panel comes from: downloaded or built here.
- A deploy step or a worker that needs Node, npm, pnpm or Go now says that it is not installed and where to get it. A new installation no longer brings these; install them on the Runtimes page or with `lab setup stack`.

### Fixed
- Tables in the Documentation, and in the window that shows what is in a backup or a folder, were cut off on the left: the text touched the edge of the highlighted row, and the backup window could scroll sideways. A table in the Documentation also keeps its distance from the heading above it now.
- Settings > Public domain: the first press on the button that signs in to Cloudflare could say that there was no sign-in link, while a second press worked. The panel now waits until macOS has started the sign-in.
- The log files of the public domain can only be read by you, like the other files in that folder. The folder itself was already closed to others.
- The **.env** tab of a site that only forwards to another service showed an error and a button that could never work. It now says that the site has no `.env` in the panel. System sites do not have the tab, and the `.env` of Go, Python and Next.js projects made in the panel can be opened now.
- System > DNS could say that encrypted DNS was not answering, although only one question was late. The panel now asks again first.
- Security > Devices allowed to open the panel: a Mac without Tailscale showed an error that asked you to wait. It now explains that the panel can only be opened on that Mac.

### Security
- Before a downloaded panel is used, its checksum, its contents, its commit and its version are checked. A package that fails a check is never used, and is not replaced by building without telling you. `SECURITY.md` says what these checks do not prove.

## 1.8.0 (29 December 2026)

### New
- **Permanent public addresses.** A site can now be open at a name on your own domain, such as `https://shop.example.com`. It does not change, has no time limit, and comes back after a restart of the Mac. The random temporary address is still there: the Public tab of a site has both choices. Your domain has to use Cloudflare, where the free plan is enough.
- **Settings > Public domain.** You set up the domain once for all sites. The card shows one next step at a time, also when the domain is not at Cloudflare yet, and lists the sites that are open.
- **An address for the GitHub webhook.** One switch lets GitHub reach the webhook receiver, and nothing else of the panel, so that a push can start a deploy. The Deploy tab of each site shows the full address, ready to copy.
- MacPanel never changes a DNS record that already exists. It deletes only the records it made itself. A record that Cloudflare does not let it delete is named, so that you can delete it yourself.
- In Terminal: `lab public domain status`, `lab public domain set`, `lab public domain login`, `lab public domain remove`, `lab public fixed` and `lab public hook`.
- **The Updates page has a new tab, MacPanel version.** It shows the current version, when it was installed on this Mac, and whether there is a newer one. **What's new** can be read there before you install. When you skipped a few versions, the changes of all of them are shown.
- **Version history** lists every version with its changes and when it was installed on this Mac, also from Terminal. Updates that failed or were cut off are listed too. Older installs are taken from the panel log when it still has them, so some may be missing.
- The release notes are in Indonesian as well as English. A version that has them in one language only says so.
- After an update, the Available tab shows the link **See what's new** until you open or close it, for at most 7 days.
- API: `GET /api/updates/versions?lang=` (id or en). In Terminal, `lab update panel --notes` prints the notes of the newest version that was fetched, without internet.

### Changed
- A site that is paused keeps its permanent address. Visitors get a 404 page until the site is active again. A temporary address still closes.
- The weekly summary counts a site with a permanent address as open to the internet, except while it is paused.
- The dialog that updates MacPanel shows what the update brings. The link to GitHub is still there.
- Settings > About MacPanel: the version number opens the new tab, and **Check for updates** opens the list of updates.
- `lab uninstall` disconnects the domain first: the permanent addresses, their DNS records, the tunnel and the credentials.

### Fixed
- Two sites that were opened to the internet at the same moment could get the same internal port.

### Security
- Only an admin in the browser can set the domain, sign in to Cloudflare, or open a permanent address, and has to confirm with the password. API tokens and `panelctl mcp` cannot do it.
- The sign-in link of Cloudflare is shown to an admin only. It is never stored in a job or in Activity.

## 1.7.0 (29 December 2026)

### New
- **AI agents can use the panel.** `panelctl mcp` is an MCP server over stdin and stdout for agents such as Claude Code and Hermes, on this Mac or from another computer over SSH. It uses the API tokens you already have and opens no port. A `read` token shows 14 tools that only look; `operate` adds sites, databases, dumps and starting services; `full` adds pausing and deploying sites, stopping services, backups, and the output of workers and cron jobs. Whatever stops something has to repeat the name of its target. There is no tool that deletes, restores, installs updates, changes the firewall, access or the WAF, publishes a site, or shows `.env` files or credentials.
- Settings > API tokens has a section "Connect an AI agent" with the command for Claude Code and the configuration for other agents. The guide explains how much to trust an agent with each token level.
- **Uptime of every site.** The panel checks each site once a minute and keeps the result for 90 days. The General tab of a site has a new **Uptime** card with the percentage, the average response time, a column per day (per hour for the last 24 hours), and the latest outages with their time, length and reason. "Down" means the same as in the list of sites and in Alerts. An outage starts after two failed checks in a row. Time when the Mac or the panel was off, or the site was paused, in maintenance, or waiting for a stopped Docker, shows as "not recorded" and counts neither as up nor as down.
- The weekly summary on your phone names the number of site outages and the longest one, only in a week that had any.
- API: `GET /api/sites/{name}/uptime?days=` (1, 7, 30 or 90) for one site and `GET /api/uptime?days=` for all sites that the account can see.

### Changed
- **Updates** opens at once with the result of the last check and its time. When that result is older than 30 minutes, or packages have just changed, a new check runs in the background and the list replaces itself, without touching the dialog, search, or filter you are using. All open pages and devices share one check. **System > Packages** works the same way.
- Updates: the last result is still there after a restart of the panel. It is thrown away when the version of MacPanel has changed.
- Updates: a package that was just installed leaves the list right away, also when Homebrew updated it along with another one. A package whose state is not certain, for example because it was just unlocked, can be installed only after the next check. What an update changes is still worked out again each time you press the button.
- Updates: when a check fails, or one source cannot be reached, the last known updates stay in the list and the page says so.
- The guide explains how to reach a Mac with FileVault after a restart: on macOS 26 and later the disk can be unlocked over SSH from the home network. It also lists what to prepare while you are still near the Mac.

### Fixed
- WAF: the page did not open, and `lab waf status` stopped with an error, when the settings file was valid JSON with a value of the wrong kind in it. The parts that are right now stay in use, the wrong ones are empty, a copy of the file is kept, and the page shows the warning about damaged settings.
- WAF: a damaged entry in the settings could turn into something nobody asked for: a number or a list became a browser name to block, and an entry with a wrong list of sites could hold for all sites. Such an entry is now left out and reported.
- Maintenance mode and the custom error pages of every site looked switched off in the panel when one value in the WAF settings file was of the wrong kind.
- `panelctl` printed the token in its error message when the token file held a second line. It now refuses anything that does not look like a MacPanel token, without showing it.

## 1.6.3 (29 December 2026)

### Changed
- Updates: a few updates in a row now share one backup. A complete backup from the last hour is used again, and the log of the job names it. An update that touches a database still makes a new backup every time.
- Backups: the ones made before an update have the label "Before an update" and are counted separately. The latest two are kept, so they no longer push out your scheduled and manual backups. Backups made before this version count as ordinary ones.
- Backups: a backup made before an update no longer takes the place of the scheduled one. When only the scheduled backup is late, the alert says so.

### Fixed
- The page of a paused site no longer shows a request number. Visits to a paused site are not recorded, so that number could never be found on the WAF page. Other error pages still show it.

## 1.6.2 (29 December 2026)

### Fixed
- Alerts: in the history of the bell, an alert that is still active now opens its page when you click it, like in the list itself.

## 1.6.1 (28 December 2026)

### Changed
- WAF: **Off** now switches off the rules against attacks only. The block list still applies on such a site, and its visits are counted in Analytics. Until now both stopped as well. The limits per visitor and for sign-in stay off, as before.
- WAF: one IP address, browser, page or country can have an entry for all sites and another one for chosen sites, for example blocked everywhere but allowed on one site. The entry for a site wins there. Each has its own row, and removing one leaves the other. In the terminal and the API, an entry for chosen sites is now removed by naming those sites.
- WAF: the tab "Block" is now called "Block list", and the tab "Per site" says what Log only, Block and Off do.
- **Read-only accounts**: buttons and fields that change something are now visible but cannot be used, on every page. Before, some were hidden and others only failed after a click. Searching, filtering, opening, copying and the settings of the own account work as before.
- Overview: the state of the server comes first, the "Start here" card is below it.
- Docker apps, updates, disks and Laravel suggestions: the buttons in a list have the normal style. The main color is kept for the one main action of a card or a dialog.
- Texts say "Tailscale" or "devices on your Tailscale" instead of "tailnet". Commands and file names have not changed.
- English: the "Package holes" tab is now "Package security".

### Fixed
- WAF: when the settings file is damaged, the WAF page says so and names the copy that was kept. Until now the list was empty without a word.
- Tablets: short labels such as "Not installed" and "Failed (code 1)" no longer break into two lines.
- Titles of empty lists no longer end with a full stop, and the activity log uses the same Indonesian word for "password" as the rest of the panel.

## 1.6.0 (28 December 2026)

### New
- **Clear error pages**: when nginx refuses a visitor or an app does not answer, a readable page explains it instead of a bare "403 Forbidden", in Indonesian or English, light or dark. On your own devices it also names the cause and links to the panel. Error pages of your apps are not replaced.
- **Request number**: every error page shows one. Look it up on the WAF page to see why a visitor was refused.
- **Maintenance mode** per site: visitors see "under maintenance" with your own text, while your own devices still open the site.
- **Error pages of your own** for 403, 404, 502 and 503, per site.
- **Paused sites** show a page that says so, instead of a connection error in the browser.

### Changed
- The sample page of a new site has the same look.
- While MacPanel restarts, its address shows a page that reloads by itself.
- An `error_page` in the configuration of a site has to be written before the `include` of `tailnet_only.conf`. Existing sites are put in this order by the update.

### Fixed
- Backup: the age in "Delete older than" could be changed while the old copies were being counted. The question then named the first number, and more was deleted than it said.
- WAF: a note such as "token: leaked" on a block made the WAF page fail to load. Taking an address off the list for one site opened it on every other site too. A block on a page address with a space or another special character never worked.
- WAF: a settings file that cannot be read is kept as a copy instead of being replaced without a word, and a full disk no longer leaves half of a change behind.
- A site whose access list is included in an unusual way kept the WAF and the statistics from being set up on every site.
- Analytics: a deleted site came back in the numbers, and a new site with the same name showed the visits of the old one. Visits that arrived while the log was being shortened were not counted. "Page views" rose by thousands of percent after the update to 1.5.
- Analytics: visit logs were cut to five files, also when 14 or 30 days were chosen.
- Analytics did not say why browsers, devices and sources were empty for today on the day of the update.
- One project that could not be checked for package holes made the panel check all projects every 6 hours.
- The Backup page called a Docker app that was left out `docker:<name>` and sent you to the Apps page. It now shows its name and links to the Docker page, where it is started.
- Sign-in: the cursor is in the code field after the password.
- Phones and tablets: links and checkboxes that were too small to tap, and dates and numbers that ran into each other or out of their card at 320 px.
- Some texts named a page or a button that does not exist, such as "Tasks" for Workers and cron, "Open Backup" for Backups, and "Log out" for Sign out. Pausing a site was called "Disable site" in the list of jobs.
- The guide left Analytics and WAF out of the menu map, and did not explain how to find the cause of a 403 or 503 page.
- One backup that failed made automatic updates report that there was no recent backup, although an earlier one was fine.
- Links from Analytics to a site opened its General tab instead of its Traffic tab.

## 1.5.0 (28 December 2026)

### New
- **Analytics**: page views, visitors, sources, countries, browsers, devices, bots, errors and the latest requests, for all sites on one page and for each site in its Traffic tab, from today up to 1 year. Counted from the nginx log on your Mac, without a script in your sites.
- **WAF summary**: a chart of what was refused and what was logged, by kind, site, IP, country and the pages tried most often.
- **Block more than addresses**: by browser name (user agent), page address or country, besides IPs. For countries you can also choose the only ones that may enter.
- **Block on chosen sites**: every entry holds for all sites or only for the ones you choose.
- **How long visit logs are kept** can be set, and the logs of one site or of all sites can be deleted, on the Analytics page.

### Changed
- The WAF page is divided into tabs: Summary, Block, and Per site.
- The period "24 hours" is now "Today", counted from midnight.
- nginx access logs are kept for 7 days by default; before, they were only cut by size. Lines that are older are deleted after the update. Choose 14 or 30 days on the Analytics page if you need them longer.

### Fixed
- Visits could be counted twice when two pages of the panel asked for them at the same moment.

## 1.4.0 (28 December 2026)

### New
- **Package holes**: the Updates page compares the composer, npm and pnpm packages of your projects with published security holes, every week. It names the version that closes them, keeps packages for development apart, and raises an alert for critical holes that go to the server. Projects are only read, never changed.
- **Support dates**: the Updates page says until when your versions of PHP, Node, Python, Go, the databases, Redis and Laravel get security fixes, and what uses them. An alert appears 30 days before a version in use reaches its end.
- **Compare with the example**: the .env tab of a site lists settings that are in `.env.example` but missing or empty in `.env`, and settings that are written twice. Only names are shown, never values.
- **Weekly summary**: one message a week to your phone about alerts, backups, sites, disk space and updates, also when all is well. Off by default; turn it on in Settings.
- **Public access without a time limit**: a site can stay open to the internet until you turn it off. After a restart of the Mac it comes back by itself, and the panel tells you the new address.
- **Change the time limit of public access** while the site is open. The address stays the same.
- **Recent visitors on the WAF page**: the addresses that really opened your sites, with a button to block one or its range. Every blocked address says how many requests it refused, or that it was never seen.

### Changed
- The Updates page is divided into tabs: Available, Package holes, and Support dates.

### Fixed
- Sites with an access list of their own in nginx were not covered by the WAF: blocked addresses could open them and their visits were not counted. The update adds the missing line to those sites.

## 1.3.1 (28 December 2026)

### Fixed
- A site that is restricted to your own devices answered every visitor with "403" when it was opened to the internet through a tunnel. Such a list of addresses is now left out there, as was already done for the tailnet list. Rules that close a part of the site stay in force.

## 1.3.0 (28 December 2026)

### New
- **Restore test**: every week, a backup is restored for real into a temporary place on the Mac, its files, databases and tables are counted, and the copy is thrown away. The Backups page says when that last worked, and an alert appears when it does not.
- **Extra folders in backups**: choose other folders in your home folder, such as documents, to go into every backup.
- **Commits not sent**: the Backups page lists git repositories with commits, changes or stashes that exist only on this Mac, and an alert appears after a week.
- **What is in a folder**: click a folder in System, Disk space to see the size of each part and when it was last used.
- **Failed Laravel jobs**: Laravel sites have a Queue tab with the failed jobs, the reason, buttons to try them again, and the latest errors from the log of the app.
- **macOS updates** are shown on the Updates page. The panel only tells you; you install them in System Settings.
- The panel has its own icon and opens like an app when you add it to the Home Screen of an iPhone.

### Changed
- The Backups page is divided into tabs: Status, Contents and schedule, Clean up, and Git repositories.

### Fixed
- Restoring all PostgreSQL databases onto a new Mac stopped halfway when the `dev` account of the old Mac was no superuser. MySQL did the same when the old Mac had only one of the two root accounts.
- Passwords inside an address, such as `mysql://user:password@host`, are now masked in logs and job output.
- The list of processes could fail to load when a command line ended in something that looked like a password or token.
- Messages that start with a name such as macOS no longer get a capital letter in front ("MacOS").

## 1.2.0 (28 December 2026)

### New
- Three styles in Settings, Appearance, each based on an open-source design system: **Konsol** (Kumo by Cloudflare), **Repo** (Primer by GitHub), and **Mainframe** (Carbon by IBM).

### Changed
- The styles Kertas Teknis, Bengkel, Ruang Mesin, and Kaca Dingin are gone. A device that used one of them now shows Studio.
- Messages about held updates say **version locked**, like the button on the Updates page, instead of Homebrew's word "pinned".

### Fixed
- With an accent color of your own, the line under the current tab could be almost invisible. It now follows the background in every style.
- On small tablets, the tables of Docker apps and of Workers and cron no longer need sideways scrolling.
- On the Apps page, the columns now start at the same place in every card, and the arrow that scrolls the tabs is in line with them.
- On the WAF page, the two columns of the summary no longer touch.
- In English, the descriptions of three PHP extensions were still in Indonesian.
- Stopping an install at the exact moment it starts a new step could leave a half-made project folder. The cleanup now waits for that step.

## 1.1.1 (27 December 2026)

### Changed
- On the Updates page, **Pin** is now called **Lock version**. It sits next to the state of the package instead of next to the Upgrade button, and says when you do not need it.

## 1.1.0 (27 December 2026)

### New
- **Docker apps update from the Updates page.** New releases of installed catalog apps, such as ScopeWeaver, are listed there. The data is copied first, and the old version comes back with its data when the new one does not start.

### Changed
- A new version of MacPanel now has its own card at the top of the Updates page, and its dialog is easier to read.

## 1.0.0 (27 December 2026)

Update from the Updates page with **Update MacPanel**. From 0.3.1 or older, use Terminal once more: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

### New
- **History of workers and cron jobs**: when each one ran, for how long, and the output of a run that failed.
- **Statistics per site**: visits, visitors, response times, errors, and the slowest and failing pages, over 24 hours, 7 days or 30 days.
- **A light WAF**: see scanners and attacks on your sites, block or allow IP addresses, and limit how fast a visitor or a sign-in form may be used. It only logs until you choose to block, per site.
- **A failed deploy goes back by itself**, also when the site stops answering. The last five deploys can be undone from their history. The database is copied before new migrations and comes back only when you ask for it.
- **Operators**: accounts that only manage the sites and databases you pick.
- **Alerts through Telegram**, next to ntfy or instead of it.

### Changed
- The update adds two lines to the nginx settings for the statistics and the WAF, after a backup and a test. When nginx refuses them, everything stays as it was.
- Cron jobs and workers that already exist are recorded from their next run.

## 0.4.0 (27 December 2026)

This is the last update that needs Terminal: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

### New
- **MacPanel updates itself.** The bell tells you about a new version, and **Update MacPanel** on the Updates page installs it, with its progress on screen. The new version is built in a separate folder first; the old one and the panel database are saved, and put back by themselves when the new one does not start. Sites and databases keep running. Nothing is installed until you press the button. In Terminal: `lab update apply panel`.

## 0.3.1 (25 December 2026)

To upgrade from 0.2.0 or 0.3.0: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

Sites, databases and accounts stay as they are, and nothing has to be set up again.

### Changed
- The Overview no longer repeats the list of alerts. Its headline counts only important problems, with a **View** button that opens the bell; smaller alerts are only in the bell.
- **Mark as read** takes an alert out of the bell and out of the Overview, instead of only removing the number. It waits under **Already read** and comes back as new if it gets worse or happens again. Opening the page of an alert no longer marks it as read.
- An unplugged backup disk is reported from one day before the next backup, not the moment you unplug it, and once more when the backup is late. Unplugging it no longer raises two alerts.

### Fixed
- Clearing the package cache (`lab proxy purge`) at the moment a download finishes no longer leaves that package stuck, which made `npm install` hang.

## 0.3.0 (25 December 2026)

To upgrade from 0.2.0: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

Sites, databases and accounts stay as they are, and nothing has to be set up again.

### New
- **Edit** and **Pause** for workers and cron jobs. The form opens with what the task has now; only what you change is replaced, and the old version comes back if the new one cannot be loaded. A paused task stays off after the Mac restarts.
- An alert, also on your phone, when a cron job fails or a worker keeps stopping.
- **Restore from backup** can take one site or database back on the same Mac. Tick it to replace it: the current version is kept first, a failure puts it back, and **Kept versions** swaps the two whenever you want. The `.env` file and the site's settings stay.

### Fixed
- Two dumps of the same database within one second no longer replace each other.
- Moving to WARP while **All apps** is on no longer cuts off the browser for up to a minute, and no longer leaves an alert that the system proxy was turned off.

## 0.2.0 (25 December 2026)

To upgrade from 0.1.0: `cd ~/MacPanel/server/panel && git fetch && git switch stable && ./install.sh --yes`

Released versions are on the `stable` branch. Sites, databases and accounts stay as they are. nginx files you changed yourself are kept: the new version is saved next to them as `.new`, and the installer lists them at the end.

### New
- **System > Proxy** sends the Mac's traffic through Cloudflare WARP, Tor, your own proxy, or a Trojan, VLESS, VMess, Shadowsocks or Hysteria2 account. It covers the apps that follow the macOS proxy setting, or all apps. When the connection drops, a guard turns the proxy off until it is back; in strict mode it holds the traffic instead.
- **System > DNS** has encrypted DNS for this Mac and your Tailscale devices, and a test that shows whether your network intercepts DNS.
- **Restore from backup** on the Backups page: pick a backup, tick sites, databases, workers and cron jobs, read the plan, and get a result per item. It is also the way to move to a new Mac, but that has not been tried on a second machine yet.
- Backups can go to an external disk, and a backup counts only after its checksum is verified there. `.env` files and other secrets are included only when you provide an `age` public key, and are then encrypted.
- **Secrets in backups**, a new card on the Backups page, takes your `age` public key, installs `age` when it is missing, and offers a backup right away. Before, this only worked from Terminal. A private key pasted by mistake is refused in the browser and never sent.
- The **Log** tab of a site also shows the app's own log (Laravel, WordPress) and its PHP errors, for admins. Every log viewer in the panel now has a filter, 100 or 500 lines, follow, copy and download.
- **Change version** on the Databases page moves MariaDB, MySQL or PostgreSQL to a newer major version. It rehearses on a copy first, and the real switch goes back by itself when something does not match.
- The Docker page has a catalog of apps such as Uptime Kuma, Gitea, n8n and Vaultwarden, and accepts extra catalogs from a Git repo. Docker data can move to an external disk.
- **Add site** starts from where your code is: a new folder, a folder you already have (its type, served folder and PHP version are recognised), a Git repository, or an app on a port. Private repositories use a deploy key that belongs to the panel, not your own SSH key.
- The **Deploy** tab sets up a Laravel project you just cloned: `.env`, database, `composer install`, `APP_KEY`, migrations and storage link. New deploy steps clear the Laravel cache, link storage, and restart queue workers.
- The **Public** tab of a site opens it to the internet for a limited time through a Cloudflare Quick Tunnel.
- **System > Firewall & ports** blocks ports from the panel. Before, it only printed the commands.
- The **Security** page shows active sessions and sign-in history, and can limit which Tailscale devices may open the panel. The panel warns you a minute before it signs you out, and admins can set that time from 15 minutes to 12 hours.
- Turning on 2FA shows a QR code to scan, in the browser and in Terminal. The key is still there as text for when the authenticator app is on the phone you are using.
- **Automatic updates**, off by default, install the command-line tools that are safe to update once a week or once a day, or only tell you about them. New PHP, Node, Python and Go series are listed separately and are installed next to the old ones.
- The version you have is at the bottom of the side menu and under **Settings > About MacPanel**, and `lab --version` prints it. **Updates** compares it with the newest version.
- Disk cleanup also finds large files, old installers, apps, and the dependencies of projects you stopped working on. Installers and apps go to the Trash, and you can protect entries.
- The installer stops on an Intel Mac or with an old Node before it changes anything, says what you miss when you answer `N`, explains why a password is refused and asks again, and lists only what is left to do.
- Long actions run in the background, with progress and results under **Jobs** in the top bar. Alerts can be marked as read and keep a 30-day history.
- One suffix for all local sites, `.lab` by default, can be changed under **Settings > Local domain**.
- `./install.sh --with recommended` also installs PHP, a database, Redis and runtimes. Every run ends with a check of each piece, which you can repeat with `lab setup check --lang en`.
- MariaDB, MySQL, PostgreSQL, Redis and mise can be installed from the panel. Before anything is downloaded you see the size, the disk space and the port, and which program is in the way if that port is taken. An install that fails says how far it got, and trying again continues from there.
- **Start here** on the Overview lists what is left to do on a new Mac, with a button for each step, until everything is done or you close it. **Settings > Installation health** shows every part with the reason and the next step, and the guide has a quick start for your first Laravel site.

### Changed
- The architecture document and the decision record are in English, like the code.
- A core service that you stopped yourself shows as **Turned off** and no longer raises an alert, also not on your phone. One that goes down by itself still does.
- Read-only accounts and API tokens below `full` can no longer read the logs of workers, cron jobs and containers: like the logs of an app, they can hold visitor data.
- There are seven styles instead of four, and Studio is the new default. A style you picked earlier stays.
- The guide, messages from the server, job logs and phone alerts are available in English as well as Indonesian.
- Memory, processes, packages, DNS and Tailscale have their own tabs on the System page. Uninstall moved to the bottom of Settings.
- **Stop** keeps a service off after the Mac restarts, until you press **Start**. Before, MariaDB, 9Router and Uptime Kuma came back on their own; if you stopped one of them with 0.1.0, run `lab service stop mariadb` (or `9router`, `uptime-kuma`) once after the upgrade.
- A database that is turned off no longer cancels the backup. The rest is saved, the backup is marked **Partial**, and the last backup that still has that database is kept.
- The Backups page opens with the latest backup: when it was made, on which disk, whether it can be read right now, and what is missing from it.
- A push that arrives during a deploy is deployed afterwards instead of being dropped.
- Uninstall covers everything the panel installs and shows the full list first. Databases that are not in the backup are left alone.
- PHP 8.6 and later work. A PHP version or runtime that a site, worker or cron job still uses can no longer be removed.
- Deleting a site can also delete its folder. The folder is kept in `backup/replaced` until you delete it for good.
- New PHP workers and cron jobs use the PHP version of the site that owns their folder. Existing ones do not change.
- The Docker button **Clean up unused** is now called **Clean build leftovers**. It does the same thing.
- A backup without the database of a Docker app is marked **Partial** when that data may be newer than the last backup that has it, and that last backup is kept. Before, only the log said so.

### Fixed
- Times are written with 24 hours and a colon everywhere, like the schedules. Before, one card could show `2:31 AM` (or `02.31`) next to `02:30`.
- Search: a guess at a typo is shown only when nothing else matches, so `api` no longer finds Mailpit.
- Runtimes: the example of a version is one that the field accepts.
- Turning automatic updates off is saved before their background job is removed, so an interruption cannot leave them "on" while nothing runs.
- Settings: the circle for a color of your own shows a dropper, instead of a green dot that looked like a chosen color.
- With a full disk, a background job (such as Cleanup) can be followed to its end. Before, it ran, but the panel showed an error and no result.
- Confirmation dialogs tell a read-only account that the action would be refused, instead of asking it to type a name first.
- A service whose port is held by another program is no longer shown as running, and starting it says which program is in the way.
- Restoring a PostgreSQL dump emptied table rows that start with `GRANT`, `REVOKE` or `ALTER ... OWNER`, and MySQL and MariaDB rows lost text like `DEFINER=...`. If you restored a dump with 0.1.0 and it may contain such rows, restore it again.
- A backup that stopped halfway counted as the newest one, and backups failed on a Mac without all three database engines.
- Updating PHP could leave every PHP site answering 502.
- When an update of MacPanel failed to build, the running panel lost its interface. It now keeps the old one until the new one is ready.
- Overview said that all services were running while a site was down or the disk was almost full. A worker that had stopped was shown as scheduled, and a failed cron job only showed a number.
- The boxes for extra domains and IP limits of a site only took one line when typing, a paused site could not be deleted from the panel, and the form for workers and cron jobs left out PHP 8.2.
- The panel lost track of actions that took longer than 5 minutes, and dumps over 100 MB could not be uploaded. The limit is now 256 MB.
- For a site that serves its `dist` or `build` folder, the **Deploy** and **.env** tabs looked in that folder instead of in the project.
- Stopping `lab site add` halfway could leave web server files behind for a site that does not exist.
- When the same backup is on two disks, delete and move act on the copy you picked. Before, the panel locked one of the two rows, and in Terminal the wrong copy could go.
- **Clean up** on the Backups page deletes exactly what the preview listed, or nothing when the list has changed since.

### Security
- dnsmasq, which answers `.lab` names, starts as root from files that any program in your account can change. **System > DNS** or `lab dns lock` now moves the program and its configuration to a folder only root can change, tests the answers, and puts everything back if they stop; `lab dns unlock` returns to the old way.
- Updating Mailpit from the panel opened it to the home network. The panel now compares the listen addresses before and after an update, and restores or stops a service that opened up.
- Wrong sign-in attempts sent at the same moment are all counted, and guesses from elsewhere no longer lock out your trusted devices.
- API tokens and 2FA recovery codes are shown only once, and one click outside the dialog used to close it for good. The first click now warns you.
- Logs of workers, cron jobs, services and containers also mask passwords and tokens inside JSON, PHP arrays and database addresses. Before, those forms were shown as they are.
- `SECURITY.md` lists what has been reviewed, what has not, and the addresses the panel contacts by itself.

## 0.1.0 (first public release, macOS only)

MacPanel is a self-hosted web control panel for a Mac (Apple Silicon) used as a development server: the aaPanel/cPanel experience, native, reachable only over a private network such as Tailscale.

**Sites and runtimes:** nginx sites (PHP, static, reverse proxy), per-site PHP 8.2-8.5 with PECL extensions, local HTTPS (mkcert), rewrite rules, config history with automatic rollback, optional Apache (`.htaccess`) behind nginx, Go/Python/Next.js projects, Composer, deploy and GitHub webhook.

**Data:** MariaDB, MySQL and PostgreSQL (create, dump, restore, extra users with privileges, root password rotation), Redis with required password, Adminer.

**Operations:** services and optional apps, workers and cron on launchd (Shell, PHP, Node, Python and URL task types, full cron schedules, `@reboot`), scheduled local backups, disk and memory cleanup (`lab clean`, `lab mem`), staged uninstall (`lab uninstall`), Tailscale status, exposure checker, `pf` firewall helper (prints the `sudo` commands for you), optional Docker via Colima.

**Monitoring:** CPU, memory, disk, bandwidth and hardware health with history, alerts (in panel and optional ntfy push).

**Security:** loopback bind, password + TOTP (per account), step-up for destructive actions, hash-chained audit log, admin/viewer roles, scoped API tokens with `panelctl`, strict CSP, no web shell, no `sudo` from the web.

**Interface:** four styles (Kertas Teknis, Bengkel, Ruang Mesin, Kaca Dingin) with light/dark and accent colour, global search (Ctrl K), profile menu with avatar or photo, per-account language (Indonesian and English, more can be added with one file), skeleton loading, responsive down to 320 px, accessible (keyboard, 44 px targets, reduced motion), configurable panel logo and favicon.

**Install:** `./install.sh` (never uses `sudo`; `--dry-run` shows the plan), with a guided finish for the admin account.

### Known limits
- macOS on Apple Silicon with Homebrew only. No Linux support yet.
- The interface is fully Indonesian/English, but the in-panel user guide, hardware/network/disk-forecast alert texts, the disk-cleanup catalog descriptions and server error messages are Indonesian only.
- Backups are local only (no offsite upload). No ACME/Let's Encrypt (local mkcert only), no email/Telegram/webhook notifications (ntfy push exists).
- The installer's system steps were verified on the author's machine, not on a freshly provisioned Mac.

## Development notes

<details>
<summary>Every change between 0.1.0 and 0.2.0, newest first. You do not need this to upgrade.</summary>

These notes were written while the work was going on, so some entries describe something that changed again later. The 0.2.0 section above describes the result.

- Keyboard use of the panel frame: the phone menu takes focus and closes with Esc, header menus close when you tab out of them, and a dialog keeps the keyboard after an action fails. Focus no longer jumps to the top of the page after Refresh, Mark read or a rejected password.
- Browser tabs and history show the page name. An unknown address says so instead of silently showing the Overview, and a damaged link no longer breaks the whole panel.
- A failed job shows its message once in the corner tray, and a finished job can no longer go back to Running. Text colours in the light styles have enough contrast on every background, and the header no longer shifts sideways between short and long pages.
- Collapsible sections now look the same on every page: a header bar with an arrow, and the content inside the same frame, so it is clear what belongs to the section that was opened. Package and connection details open in a frame as well.
- With All apps on through any connection other than WARP, the Mac's own DNS now goes through that connection too; before, it went out directly and the network operator could redirect it. The DNS card says when WARP is handling DNS. All apps has to be set up once more.
- Alerts can be marked as read, and a 30-day history shows when each alert appeared and was resolved. Closing a disk image or releasing a disk from the panel no longer raises an alert.
- After a restart, a VPN connection whose network is not ready yet shows Connecting and is retested every few seconds, instead of showing Cannot connect. Spare servers with an old failed test are tested again when their list is opened.
- WARP for all apps no longer reconnects each time Tailscale's control server addresses rotate: their published ranges are excluded once, and the list is left alone while the network is changing.
- Losing the network while WARP covers all apps no longer removes the Tailscale exclusions, which left Tailscale offline for minutes.
- Mounted disk images (`.dmg`) can be ejected from System > Disk space.
- Switching to WARP no longer hangs or takes half a minute: system commands in the All apps service have a time limit, a frozen service restarts itself, and the Tailscale exclusion list is left alone when it is already good. A stuck service can be set up again from the Proxy tab. All apps has to be set up once more.
- Switching connections from a browser on the same Mac no longer shows an error when the network change cuts the reply: the panel reads the result instead. Uninstall also returns WARP to Proxy mode and removes its guard.
- Proxy tab is clearer: the Status card now says when WARP already carries all apps from its own app instead of claiming there is no proxy, the WARP mode list shows the real mode and offers Full (TCP and UDP), each coverage says what happens to TCP and UDP, and a set up that has to be repeated is visible right away.
- All apps now carries UDP, so video calls and games go through the connection. The panel measures whether a VPN server really carries UDP; if it does not, UDP stays closed and the panel says so. Cloudflare WARP uses its full tunnel for this, with the Tailscale servers excluded so remote access stays up, and returns to Proxy mode afterwards. All apps has to be set up once more from the Proxy tab.
- Fix: scheduled backups to an external disk never ran. macOS refuses scripts started by a schedule access to external disks, and the backup stopped without a message. Schedules now run through the panel, which has that permission, and a refusal is reported.
- Fix: a server error or a dropped connection no longer shows the login form. The panel says so, retries by itself, and returns to the same page after a real sign-in.
- Fix: a slow old answer could replace newer data on screen.
- Fix: long actions (installing tools, encrypted DNS, setup) were cut off by nginx after 5 minutes although they went on. Only the panel's own site waits longer now. `lab setup upgrade` applies this and runs on every deploy.
- A push that arrives during a deploy is deployed once afterwards instead of being dropped. A backup missed because the Mac was off is made up once after login.
- Fix: uninstall level 3 could accept a backup folder inside a folder it deletes. Database switches and Docker data moves are no longer stopped after 30 minutes, before their rollback could run.
- Fix: a failed Docker data move could leave Docker off or without its data disk; a failed domain suffix change could stay half done; proxy site settings could not be saved; a failed app or database installation blocked the next try.
- PHP 8.6 and later can be the default for the terminal. Turning off encrypted DNS or the system proxy no longer waits behind long jobs.
- Typed confirmation words follow the panel language. Phones: search results, the PHP dialog and long site names no longer run off the screen.
- Studio is now the default style and the first in the list. A style you picked earlier stays; Settings > Appearance has a button to go back to the default. The page no longer flashes another style or font while opening.
- All seven styles, light and dark: disabled buttons, field borders, focus rings, hover states and chart colours now have enough contrast, and pages no longer overflow on 320 px phones.
- User guide (Indonesian and English), README, DESIGN, SECURITY and CONTRIBUTING rewritten to match the current panel, with a test that checks links and `lab` commands.
- Fix: after the proxy guard turned the system proxy back on, or gave up, it stopped itself halfway, so the proxy could be left without a guard.
- Fix: a backup that stopped halfway counted as the newest backup. Backups now appear only once they are complete.
- Fix: removing a worker named `api` also removed a separate worker named `api-2`; a failed worker restart was reported as a success; a stopped Tor or custom connection came back at the next login.
- Fix: long actions could finish without the panel showing their result; starting Docker from Apps was cut off after two minutes; turning "All apps" off waited behind long jobs; a warning that became critical could go unsent.
- Fix: switching site, tab or Redis database could leave the old form or rows on screen, so a save or delete went to the wrong target. Unsaved input is no longer lost on reload, and ticked rows in disk cleanup stay ticked.
- Overview and Monitoring say so when data cannot be read, instead of showing "all fine" or zero. Result messages go away by themselves. Docker, Tailscale and device lists have search and paging. More server texts are translated.

- Fix: a VPN connection that failed one check right after a restart stayed marked as failed, and could not be chosen, although it worked. Old failures are now tested again.
- "All apps" now turns on with one press and stays on. The panel confirms it by itself once it can still be reached through the new network; if not, the Mac goes back to its old network as before.
- Fix: with "All apps" on, apps that try IPv6 first failed instead of falling back to IPv4, because IPv6 connections were accepted and then closed. IPv6 is now refused at once by a route. This also made the trial report "the internet does not work" while it did.
- Fix: on a network with IPv6, "All apps" cut the WARP connection it was using, so every app lost the internet. The WARP servers, IPv6 for programs that must go out directly, and the addresses Tailscale is using now stay on their normal route.
- The message about a failed "All apps" trial now goes away by itself after 10 minutes, or when you turn the proxy on another way. A failed trial no longer adds a bell alert; only a mode you kept that later stops does.
- Fix: "All apps" could not start on a Mac with IPv6 turned off, or in strict mode on a Mac without Tailscale.
- Fix: with strict mode on, "All apps" cut off Tailscale, the VPN and itself, so the trial always failed. The routes that hold traffic no longer block programs that must go out directly. Set it up again from the Proxy tab to get this version.
- "All apps" coverage is now set up and removed from the Proxy tab with your Mac password, like encrypted DNS. Terminal is optional. New: `lab tun setup` and `lab tun remove`.
- Fix: the message and the bell alert about a failed "All apps" trial could not be closed. The Status card now has **Dismiss message**, which clears both; `lab tun off` does the same.
- Fix: the "All apps" trial could stop within a second with "the internet does not work through this connection", because it tested the internet once while macOS was still switching routes. It now keeps testing for about 20 seconds and logs why a test failed. Run the setup script again to get this version.

- Fix: encrypted DNS was switched off for good after a restart, because its guard gave up after 3 seconds while the network was still starting. The guard now waits, ignores a network that is down, and when the chain itself fails uses the original DNS only until it recovers. The card shows this as "On, on hold".
- Fix: on System → Disk space, a box ticked just as the cleanup list appeared could be cleared again.
- Restore from backup says when the key works, and a backup that is still being written is shown as "In progress" instead of "Incomplete".
- Backup → **Restore from backup** (`#/backup/pulihkan`), for moving to a new Mac: pick a backup, tick sites, databases, workers and cron jobs, read the plan, and get a result per item with the failed step and what to do. It restores files, `.env`, the database and its user, packages, build and address, then checks that the site answers. Existing sites, folders, databases and workers are never overwritten; one failure does not stop the rest; running it again continues. Workers and cron jobs come back **off** and are turned on from Workers and cron. Backups are verified against `SHA256SUMS`, archives are treated as untrusted, and the `age` key travels only through the request body and stdin. Works with older backups and says what they lack. API: `GET /api/restore/backups|plan`, `POST /api/restore/check|run`; CLI: `lab restore list|check|show|apply`.
- `lab worker|job enable <name>` and `POST /api/tasks/{kind}/{name}/enable` turn on a worker or cron job that was restored off. Backups now include those, and also workers whose settings contain secrets (encrypted archive only).
- Fix: `lab db restore` emptied PostgreSQL table rows that start with `GRANT`, `REVOKE` or `ALTER ... OWNER`, and removed `DEFINER=...` from MySQL and MariaDB row data. Table contents are now left as they are.
- `lab uninstall --level 1` (panel only) leaves nginx fully working. Only the panel's own site is removed; the `nginx.conf` link, snippets, certificates, `.<tld>` DNS, PHP-FPM, workers, cron and log rotation stay, so sites are served after nginx or the Mac restarts. If nginx rejects the remaining configuration, the panel site is put back and nothing else is removed. Restoring Homebrew's `nginx.conf` and removing logrotate moved to level 2. Installing the panel again keeps the list of devices allowed to open it (`addsite.sh panel` used to fall back to every tailnet device).
- The top bar button for panel jobs is called **Jobs** ("Pekerjaan") instead of Processes, also in its popover, the tray, Activity, history settings, error texts and the guide. "Processes" now only means macOS processes. Addresses and API are unchanged.
- System → Encrypted DNS moved from the Proxy tab to its own card on the **DNS** tab, below the check of local sites. Proxy → Protection keeps one line with its state and a link. It is a separate search result, says when `dnscrypt-proxy` is not installed yet, and keeps its last state when a refresh fails. `#/sistem/proxy/dns` redirects to `#/sistem/dns/terenkripsi`.
- Updates → **Automatic updates**, off by default: a scheduled check (weekly, Sunday 04:00, or daily) that installs safe command-line tools only, or only notifies. Safe is decided from the full plan, not the name; databases, runtimes, services, network, container and security tools, pinned packages, major versions, libraries on their own, Mac apps, npm apps, macOS and MacPanel are only reported. Needs a recent successful backup, stops at the first failure until you continue, never runs next to another package job or backup, catches up once after the Mac was off, and sends one summary per run. New: `lab update auto status|on|off|set|ack|preview`, `GET|POST /api/updates/auto`, `POST /api/updates/auto/ack` (step-up), alert `autoupdate`, LaunchAgent `com.macminiops.auto-update` (only while on; removed by uninstall level 1).
- Fix (updates): "Update N libraries" could upgrade PHP and, through it, a library held for a pinned database. Homebrew no longer upgrades dependents on its own; those that must follow are part of the plan shown before you confirm, the plan is compared with a dry run before anything changes, and anything that would raise a held library is held too. Held rows say why instead of offering a button that always fails. A small update that Homebrew records as compatible is allowed for a pinned package only after the new library file is compared with the one in use.
- Fix (updates): with the backup disk missing, updates ran without a backup while saying one was made. Now you have to agree explicitly (`--no-backup`), and plans that touch a database are refused. Scheduled backups are unchanged.
- Fix (updates): updating something already current ends as OK, the same target cannot be queued twice, the list reloads after every finished update, the installed version shown is the active one, and Homebrew's version data is refreshed when checking (it could stay old for days).
- Failed jobs show their reason in one line in Processes and Activity (`reason` in `GET /api/jobs`).
- System page audit with real machine state. Things that used to vanish because of a state now stay visible with a plain reason: **Block** while the firewall helper is missing or pf is off, the disk picker and internal cleanup when capacity can't be read, disks that were analyzed before but are not mounted, "Clean up unused libraries" at zero, the biggest-users, stoppable-services and swap cards on Memory, the Tailscale device list and error while disconnected, strict mode and All apps when their state can't be read.
- Fix: "safe to clean" no longer counts caches whose app is running; that part is stated separately. Disk usage per folder says how much is not in the list. Memory no longer says RAM is free while macOS reports pressure.
- Fix: the copy button for the WARP proxy address showed a raw text key; a failed connection gave the same reason twice; firewall repair commands can be copied. One word per action across the tabs (Analyze, Delete, password, Tailscale devices).
- SSD temperature now comes from SMART through `smartmontools` (no sudo), so Netdata is optional. Homebrew removed the dashboard from its Netdata package, so `stats.<tld>` is no longer listed; use the Monitor page.
- Fix: System → Disk space keeps the disk picker when only the internal disk is detected, and says plainly when no external disk is detected, with **Check again**. Hiding it made the feature look removed.
- System → Firewall & ports rebuilt around three questions: what is open to the home network (moved here from Monitor, which keeps a one-line summary), which ports are blocked, and who can log in over SSH. "Blocked" and "In effect" now come from the running packet filter, not from the rule list. **Block** on a row applies the rule after one confirmation instead of only filling in a form. **Keep it** is now at the top of the tab and stays visible when a status refresh fails. SSH is listed as "no rule blocks it"; texts that claimed it was reachable over Tailscale only are corrected.
- System → **Memory** is its own tab: one sentence on whether there is enough, biggest users, services you can stop, then swap (one line when little is used). The `sudo purge` card is gone. Alerts about leftover swap link here.
- System → Disk space: one **Analyze again** runs every scan and one **Review cleanup** covers all caches; the rest is grouped into "decide yourself" and "maintenance and history".
- System → Tailscale answers whether the Mac can be reached from outside and lists the devices (`devices`, `devices_failed` in `GET /api/tailscale`). Only the command that fits the current state is shown; the others are folded.
- The Docker tab left System (the Docker page has the same information) and Uninstall moved to the bottom of Settings. Old addresses redirect.
- `lab uninstall` covers everything the panel installs: all `com.macminiops.*` LaunchAgents including mihomo and `proxy.*`, encrypted DNS and the root firewall helper. macOS proxy and DNS settings are restored and checked before their agents are removed. **Level 1 keeps port blocks**; level 2 removes them and names the ports that reopen. Worker and cron definitions are saved to `server/saved-agents` before they are stopped. If all-apps mode (`/Library/MacPanelTun`) is installed, levels 1 to 3 list its own remover as the first step and refuse to continue until it is gone. The plan ends with an exact list of what stays.
- Fix: on Security, ticks in "Devices allowed to open the panel" that were not saved yet were lost when the data reloaded.
- Fix (English): `lab firewall` refusals and results, exposure check errors, and folder labels under Disk space no longer appear in Indonesian. `lab uninstall --lang en` prints the plan, questions, and errors in English; the panel adds the flag when it is set to English.
- Fix: cleanup stays locked until the protection list has loaded; before, it could be started a moment too early.
- Fix (layout): Monitor was wider than the screen at 768 px; the jobs table in Activity, the library table in Updates and the login history in Security no longer run out of their cards.
- System → Proxy: **All apps** coverage (TUN), prepared but **not active and not yet tested on a live system**. One switch, one choice below it: apps that follow the macOS proxy, or all apps. It needs a one-time setup script the owner reads and runs with `sudo` (`lab tun script install|remove`); without it nothing changes. It always starts with a 3-minute trial that ends by itself unless kept, enforced by the root service; routes and DNS are compared before and after; an emergency stop script works without the panel. With strict mode on, blocking routes hold traffic when the connection or the TUN program dies, while Tailscale, LAN, loopback and `.lab` are excluded. UDP and IPv6 to the internet are closed. New: `lab tun status|script|trial|keep|off`, `GET /api/tun`, `POST /api/tun/{trial|keep|off}` (step-up except `off`), alerts `tun.held`, `tun.waiting`, `tun.failed`. The panel and `lab` still never hold root: the root part owns its files, pins `mihomo` 1.19.35 by SHA-256, holds no account data, and accepts only a strictly checked one-line request.
- System → Proxy no longer claims to know the home IP. It says what is measured: whether the exit IP is the same as without a proxy ("IP unchanged"). A VPN on the router can be one cause.
- System → Proxy: **strict mode** (Protection card, `lab warp strict on|off|status`, `POST /api/warp/strict`), off by default. While on, a dead connection no longer makes the guard turn the system proxy off: apps that follow it lose internet instead of going out without a proxy. Status and the alert bell (`warp.held`) say traffic is held and offer reconnect, choose another connection, or turn the proxy off. Local, `.lab` and tailnet bypass are unchanged. With the system proxy it covers only apps that follow it. A failed switch to another connection now also puts the system proxy back on the old one.
- System → Proxy: **WebRTC per installed browser** (`lab webrtc status|on|off firefox`, `/api/webrtc`). Firefox gets a reversible switch through its documented user-level policy; previous values are restored. Chrome, Edge and Brave get short steps, because the enforced policy needs a device profile with administrator rights; no official Safari setting was found.
- System → Proxy → Connections: a connection with one server shows plain facts; one with several has "Servers in this connection (N)" with automatic or manual spelled out, "Use this server" instead of "Choose", and search and filters only above 10 servers. One state per row, and "IP unchanged" instead of "Ready" when the exit IP equals the IP without a proxy.
- Proxy connections have a **name** and **Edit** (`lab egress edit`, `lab egress server add|rename|remove`, `POST /api/egress/{id}/edit` and `/servers`). The id, port and LaunchAgent stay the same. New settings are tested next to the running ones and rolled back on failure; stored accounts and logins are never sent to the browser. Hash-like server names are shown as type plus masked address.
- **Removed:** VPS over SSH as a proxy source (guide, setup script, manual form, `lab egress vps`, `lab egress add ssh`, `/api/egress-vps`). An old entry or unfinished setup is listed as "No longer supported", never started, and can be removed together with its LaunchAgent; keys and the VPS are not touched.

- System → Packages (was: Installed) shows what you can act on first. It opens on packages installed directly instead of all of them, with new filters "Has update" and "Can be removed"; a search that only matches outside the filter offers to search all packages. Chips only for held packages; type and "came along" are plain text; website, full "Used by" list and the meaning of Held are under Details. "Update to x" opens the Updates page on that package (`#/pembaruan/<name>`) and "Manage in Apps" opens that service's row (`#/aplikasi/<id>`). Mac apps no longer link to Updates, which never listed them: the row names the available version and Details has the `brew upgrade --cask` command. 10 rows per page. "Read again" is now "Check again", as on the Updates page.
- Fix: package names on that tab broke in the middle of a word and the action column was cut off between about 990 and 1180 px; columns now have fixed widths and the name takes the rest. The page is about a third as long on phones.
- System → DNS redesigned around one question: do local sites resolve on this Mac and on tailnet devices, and if not, what to do. The two paths are checked separately (this Mac through `/etc/resolver`, normally the local resolver on port 5354; tailnet devices through dnsmasq and Tailscale split DNS), each with its address, its cause when broken and ordered commands to copy. Sites are one summary line and are listed only when one is wrong; raw files are behind a disclosure. Works without the local resolver, without Tailscale and with another suffix. `lab sys dns` returns `mac`, `tailnet` and `sites` with codes instead of the old fields, and runs its checks in parallel with short timeouts (it used to take about 2 s per site when dnsmasq was down).
- System → Processes: all processes instead of the top 40, sorted by CPU or memory, with search, paging and a "Can be stopped" filter. Development processes show project folder name and ports (never arguments or full paths). The panel's own probes are no longer listed. `Python`, `python3.14` or `php8.4` now count as python and php; in exchange anything kept by launchd, children of panel/Homebrew services and programs inside another app's bundle are never stoppable, checked in the list and again right before SIGTERM. `lab sys procs --all` is new; the default stays 40.
- System page: the address follows the open tab (reload, Back and links work), a short correct description, tabs 44 px high on phones in every skin, tabs linked to their panel for screen readers, Docker and Apps icons no longer collide, Packages is in global search.
- Shared UI: a failed refresh keeps the last data under the error; one `CommandRow` with "Copied" on its own button; one style for headings inside cards; 24 px between cards; no opacity for disabled text (contrast); stacked tables and list tools follow the content width instead of the window, which fixes the one-letter-per-line result count on tablets. Duplicate card refresh buttons on the System page are gone (Reload in the top bar does the same).
- Fix (texts): uninstall level 1 reopens ports closed with `lab firewall` (the text said the lock stays); level 3 removes the Homebrew packages MacPanel installed but not Homebrew itself; the Docker tab no longer claims the panel is read-only.

- System → Proxy → Add connection: new type **Account or subscription** (Trojan, VLESS incl. Reality, VMess, Shadowsocks, Hysteria2), backed by `mihomo` from Homebrew. Paste share links, one subscription URL (Clash YAML, plain or base64 link list) or Clash YAML; the panel saves, starts and tests it. One paste is one connection with a server picker in its details: type, masked address, delay, Test all delays, manual or automatic fastest, Update subscription, last update, traffic and expiry, search and paging. A connection counts as working only when the server in use answers, also for the system proxy guard; failures name the reason (fingerprint mismatch, untrusted certificate, port closed, timeout, no server answers, ...). CLI: `lab egress add proxy` (stdin), `servers`, `pick`, `delay`, `refresh`, `install-tool proxy`.
- One mihomo LaunchAgent (`com.macminiops.mihomo`) serves all of them, one 127.0.0.1 port each (40300-40389), controlled only through a Unix socket in a 0700 folder. Its configuration is generated from allow-listed fields, checked with `mihomo -t`, swapped atomically, reloaded without dropping other connections and rolled back on failure. Certificates are always checked unless you explicitly allow it for accounts that ask; SHA-256 pinning (`fingerprint`, `pcs`, `pinSHA256`) is supported. Subscriptions are treated as untrusted: https only without consent, public addresses only (re-checked on every redirect, no DNS rebinding), size, time and count limits, a small YAML reader that refuses anchors and tags, servers pointing at this Mac refused. Links, passwords, UUIDs and subscription URLs live only in 0600 files and are deleted with the connection.

- System → Proxy redesigned into three cards. **Status**: "Going out through: <connection>" or "Direct, no proxy", masked exit IP, one switch for the macOS system proxy, Check IP (direct vs the chosen connection, whatever its type) and a clear state when that connection is down or the guard turned the proxy off. **Connections**: one list, one chosen; WARP's mode, address, connect and unsafe-mode warning live only in its details. **Protection**: encrypted DNS. Long explanations are folded. Texts, guard log, alerts, job titles, CLI output and search no longer say WARP for things that follow the chosen connection.
- Proxy connections are no longer permanent. Every connection can be removed, including the chosen one: refused while the system proxy goes through it (the dialog offers to turn it off first), otherwise **no** connection is chosen afterwards (`active: null` in `lab egress status` and `/api/egress`). Nothing falls back to WARP: the switch is locked, `lab warp sysproxy on` refuses, and the guard drops its restore plan. A registry without `active` still means WARP. WARP is listed only when installed; otherwise it is offered under Add connection. `lab warp uninstall` now refuses while the system proxy goes through WARP instead of turning it off. Disconnecting WARP or changing its mode leaves a system proxy on another connection alone. An unfinished VPS setup has Cancel next to Continue, with the undo command for the VPS.
- The Docker apps card is gone from the Proxy tab. `lab warp app` and `/api/warp/apps` stay; an app that is still routed through the panel's proxy gets a notice with an off button.

- Proxy sources → My own VPS: a **guide** next to the manual form. Step 1 creates a dedicated ed25519 key without a passphrase (`~/.ssh/macpanel_proxy_<id>`, 0600, never overwrites a file, private key never shown); step 2 shows one readable, idempotent command for the VPS that downloads nothing; step 3 takes the single result line, scans the host key itself and only then saves, starts and tests the source. The command creates the account `macpanel-proxy` (no sudo, no password, nologin), allows the key with `restrict,port-forwarding,permitlisten="127.0.0.1:1",command="/bin/false"`, and loads its own nftables table (`inet macpanel_proxy`, output hook, that uid only, persistent through its own systemd oneshot): DNS to the VPS resolvers allowed; loopback, the machine's own addresses, private ranges, tailnet, cloud metadata and multicast refused. It stops before any change when nft, systemd or an ED25519 host key is missing, installs the key only after the limits are active, reports `AllowUsers`/`AllowGroups`/forwarding limits without touching `sshd_config`, and has an undo command (guide and remove dialog). CLI: `lab egress vps prepare|script|finish|cancel`; API: `POST /api/egress-vps`, `GET /api/egress-vps/{id}`, `POST /api/egress-vps/{id}/finish|cancel` (step-up, audited). Removing a source made by the guide also deletes the key the panel created for it. Existing manual sources are unchanged.
- Proxy sources status: exit IP (masked), country and latency from the last test, how long the VPS tunnel has been connected, last disconnect, and "VPS internal access: blocked/open" (sshd on 127.0.0.1 and 169.254.169.254 tried through the proxy). Measured only on Test or right after connecting. A tunnel that cannot connect says why, from ssh's own messages (key refused, passphrase, port closed, timeout, fingerprint changed, host not found, local port taken). Starting a VPS source now waits for the tunnel and reports the reason instead of always saying OK. Disconnects are noted by the existing system proxy guard and by the card, no new daemon (`~/.config/macminiops/proxy-state`).
- Fix: the proxy source test showed exit IPs of 12 characters or fewer in full; all are now masked like on the WARP card (`203.0.*.*`).

- System → Space and memory: new **Swap and who holds it** card under Memory. Shows swap used out of the total (`sysctl vm.swapusage`), free RAM (`memory_pressure -Q`) and macOS memory pressure (`kern.memorystatus_vm_pressure_level`), plus up to 8 processes holding the most compressed/swapped memory (the `top` CMPRS column, no sudo; 20 MB and up; labelled "compressed/swap" because macOS does not separate the two without root). Rows are classified by the CLI: a panel service (the process or an ancestor is the service's launchd PID, `sh.brew.*`/`homebrew.mxcl.*`/own labels from the services catalog; child processes merged into one row; the Colima VM process counts as Docker while colima/limactl runs) gets **Restart**, which reuses `POST /api/services/<id>/restart` (type the id, step-up, audited) with a dialog naming the effect; the panel itself and dnsmasq get no button; user apps get "close it if unused"; macOS processes (system paths, system accounts, kernel_task) get "Part of macOS, leave it"; other root daemons get "System background process, leave it". The card explains that swap can't be force-emptied, is freed when the owner quits or restarts, and that leftover swap while RAM is free doesn't slow things down. New read-only `lab mem swap` (JSON); `lab mem top` (`GET /api/mem`) includes the same report under `swap`.
- Alerts: new "swap left over while RAM is free" warning (`hw-swaphold`, codes `hw.swaphold`/`hw.swaphold.anon`) when swap stays above 1 GB with memory pressure under 50% (more than half the RAM free) for 30 minutes without a gap in the hardware samples. It names the biggest holder (read with `lab mem swap` at most every 5 minutes, only while the condition lasts) and links to `#/sistem/disk/swap`, which scrolls to the card. While it applies it replaces the generic "Heavy swap use" alert. Thresholds are constants in `internal/hardware/swaphold.go`; hardware findings may now carry their own link.

- CLI refusals in the UI language: messages that `lab` prints as `lab: <message>` and that reach the panel (Docker start refused without its external data disk or with its data folder missing; a pinned library, or one used by a pinned formula without a rebuilt version, refused on its own major upgrade; external disk mount/unmount/eject refusals, diskutil failures with their macOS hint, and the reasons and notes in the Unmount dialog) are now in the error catalog (`internal/core/errtexts.go`, 21 entries, English in `err.en.ts`). `errMsg` drops the `lab: ` prefix before matching, known `lab:` lines in a failed action's output and in the job log become a translated "Failed" summary row, and nested reasons (`not unmounted: <reason>`, `diskutil failed (code N). <hint>`) are translated too; unknown lab/OS output still shows as is. New job summaries for drive mount/unmount/eject and for the orphaned `limactl usernet` cleanup (now a `PERINGATAN:` line). The CLI side of the catalog guard now matches f-strings by shape (any `{expression}` = placeholder, implicitly joined literals merged), and a pytest fixture (`err_code`) checks that the real CLI messages map to their catalog codes. The pinned-library message now names the page "Pembaruan" in Indonesian; the busy-process list ends in "(+N)" instead of an Indonesian word; the Colima LaunchAgent pre-check also logs an English line. `err.updates.major_version_upgrades_only` now mentions libraries skipped for a major version (both languages). Unused `egress.state.active` key removed.

- Clean: the Colima image cache moved from Safe to Careful (one at a time, name retyped): it is needed to rebuild the VM boot disk and Colima does not download it again by itself.

- System → Space and memory → Mounted disks: external disks that are plugged in but not mounted are now listed under "Connected, not mounted" (name, size, format, "Not mounted"), read from `diskutil list -plist external physical` + `diskutil info -plist` (no disk names hard-coded; APFS physical store → container → volume, so the volume is mounted, not the physical partition; EFI, Microsoft Reserved, recovery and APFS system-role volumes skipped). **Mount** runs `diskutil mount <volume>`; **Unmount** on a mounted external volume opens a dialog that explains *Unmount only* (stays connected, can be mounted again) versus *Eject* (`diskutil eject <physical disk>`, gone until replugged). Before unmount/eject the disk is checked: Docker (Colima) running with its data disk symlink on that volume, or a running backup (`backup/.lock` pid alive) whose `BACKUP_DIR`/`OFFSITE_DIR` is on it, refuses with a clear reason and cannot be forced; files still open (`lsof +f`, this user's processes) are named and can be overridden only by ticking force and typing `paksa`. Identifiers are validated (`^disk[0-9]+(s[0-9]+)?$`) in Go and the CLI and must belong to a physical external disk; internal disks never get a button. New `lab sys drive list|check|mount|unmount|eject` (`--force`, `--dry-run`), `GET /api/sys/drives`, `GET /api/sys/drive/check`, `POST /api/sys/drive` (admin; unmount/eject need step-up; runs as an audited job and refreshes the disk cache). No sudo.

- Fix (Docker): starting Docker while the external disk holding the Colima data disk was not mounted yet booted the VM without its data disk and grew the VM boot disk (20 → 40 GiB); after the disk mounted every start failed with "disk shrinking is not supported" and launchd retried every 30 s. `lab service start|restart docker` (the panel's Start Docker button) now refuses with a clear message naming the disk (read from the `~/.colima/_lima/_disks/colima` symlink, not hard-coded) when its volume is not mounted or the target folder is missing, before anything is enabled, stopped or started. The Colima LaunchAgent now runs `colima start` through a fixed `/bin/sh` pre-check, so autostart at login (or KeepAlive) also exits without starting Colima while the data disk is absent and starts it on a later retry once the disk is mounted; existing installs get their plist wrapped (arguments kept) on the next start/restart from lab. Each failed `colima start` also left an orphan `limactl usernet -p ~/.colima/_lima/_networks/...` process (13 in 6 minutes); Docker stop, and start before bootstrapping, now end such processes (SIGTERM, own UID only, exact Colima networks path, and only when no `colima start`/`limactl start`/`limactl hostagent` is running).

- Fix: turning encrypted DNS on could fail once with "Bootstrap failed: 5: Input/output error" because the agent was re-registered while launchd was still removing the old one; it now waits for the old agent to go and retries the bootstrap a few times.

- Fix: the same launchd race is now handled by one shared helper (`labcli/launchd.py`: wait until `launchctl print` no longer finds the old job, then retry the bootstrap) everywhere a LaunchAgent is re-registered: backup schedule and on-mount agent, database restart and engine switch, proxy sources, registry proxy, WARP guard, encrypted DNS, public tunnel, service restart, npm update rollback, and `lab worker`/`lab job add`.

- Fix: disconnecting WARP on purpose after the guard had already turned the system proxy off left the guard's restore plan and the "turned off by guard" alert in place, so the system proxy came back by itself when WARP reconnected; disconnect now always cancels it. Proxy sources list: "In use" is shown separately from the source's real state (WARP: Connected/Disconnected), the WARP row has Connect/Disconnect, and "Use" is hidden on the source already in use.

- Updates → Libraries: a Homebrew library skipped only because of a major version (or a minor change on a 0.x version, e.g. fzf 0.75.0 → 0.76.0) now has its own **Update** button in the Skipped list. The confirm dialog shows old → new version, that it is a major change, the programs that use it and a release notes link, plus the usual plan; it runs the normal apply path (backup first, `allow_major`). `lab update apply <lib> --allow-major` accepts such a library on its own; pinned libraries, libraries used by a pinned package without a rebuilt version, and libraries skipped for any other reason are still refused (and keep no button). Major-skipped libraries are now also checked by the pinned-dependent guard, so a single formula upgrade that would pull in such a blocked library is refused too.

- Phones (iPhone Safari, 320–430 px): tables that turn into stacked cards (Websites, Monitoring traffic and top processes, Firewall rules, open ports, processes, sessions, sign-in history, Activity, Backups, Updates, System → Installed) now line up with the card padding on both sides, show one "label | value" line per field with the label always in the small UI font (Version, Port, Source were monospace), the row title (site, process, package) on its own line, and action buttons right-aligned without an "Action" label. The first row no longer stays grey: every hover effect only applies with a real mouse (`@media (hover: hover) and (pointer: fine)`), since a tap counts as hover on iOS. The top bar fits 320 px (smaller gaps; below 375 px the theme switch moves into the profile menu as "Theme in this browser"); Apps rows line up with their card and use the UI font for labels. System → Installed rows read as cards: package name, description and a small "Website" link as the title, then version, type, status chips, used by, and the action. Safe areas (notch, home indicator) are respected for the top bar, menu drawer, dialogs and toasts (`viewport-fit=cover`); dialogs never exceed the visible screen height (`dvh`) and scroll inside; text fields are 16 px on touch screens so Safari no longer zooms in on focus. The layout sweep (`ui/scripts/layout-audit`) now also reports off-screen elements, misaligned stacked rows, monospace labels, sticky hover rules, small touch targets and zooming inputs, and emulates a touch screen below 760 px; `mobile.guard.test.ts` guards the CSS rules.

- Server text in the UI language: every API error message now carries a stable `code` (and `args` for the parts that change) next to the Indonesian `error` text, which stays as the fallback (`{"error": "akun ini hanya-baca", "code": "err.core.account_readonly"}`). One catalog, `internal/core/errtexts.go` (485 messages: 268 `WriteError` literals, patterns for `"text " + x` / `fmt.Sprintf`, validator returns, every `errors.New`/`fmt.Errorf` in `internal/`, nginx policy reasons); `make gen-api` writes the Indonesian dictionary `err.id.ts` from it, English is in `err.en.ts`. The UI translates by code, or matches raw text (alerts, job output) against the same dictionary; arguments that are themselves server messages are translated too ("refused by policy: line 3: directive 'lua' is not allowed"). Replaces the Docker-only table (22 messages; `err.docker.N`/`err.backup.N` keys removed). Guards: a Go AST test fails when a message reaching `WriteError` (literal, concatenation, local variable, validator result, `LabJSON`/`pass`/`labError`, nginx `bad`/`fail`) has no catalog entry or when an entry is no longer used; the i18n parity test then demands the English text; a vitest scans every `WriteError` literal. Lab/OS output passed through `err.Error()` is still shown as is.
- Jobs in the UI language: titles for every job action the backend records (`job.<action>`, 94 new; container actions distinguished from Docker on/off), job statuses (failed, timed out, interrupted, partly done were shown as raw Indonesian codes), and a translated result summary above the job log for lab summary lines (`OK:`, `GAGAL:`, `GAGAL pada langkah`, `SEBAGIAN BERHASIL.`, `PERINGATAN KERAS:`, `PERINGATAN:`, `SARAN:`, `SELESAI:`; 100 known patterns, unknown text after the label stays as is; a test checks every pattern still exists in `cli/labcli`). The raw lab log below is unchanged. A failed action answered with 422 now shows "Failed" plus the output instead of "HTTP 422". A Go test requires a `job.<action>` key in both languages for every action name the backend records.

- Empty states across every page and feature: one `EmptyState` component with four kinds instead of a grey sentence in a dashed box. **All good** (check icon, green: Updates "Everything is up to date" with last check time, active pins and Check again; Alerts menu; no exposed services; no unused libraries; nothing to clean), **Nothing yet** (feature icon, one sentence on what the feature does, and the action that already exists on that page: Add site, Add worker/schedule, Create backup, Create database, Pull image, Add rule, Issue certificate, Analyse now, …), **No results** ("Nothing matches “q”" with Clear search / Reset filter that really empties the query and the filter; added to every searchable list that used to show an empty table: Sites, Backups, Worker/cron, Installed packages, Docker apps and containers, Activity, Docs, Redis keys, PHP extensions, cleanup lists) and **Not available** (reason plus next step: Docker not installed/off, unreadable disk or catalog). Compact variant inside cards, dialogs and the header menus; full size for page content. No animation; icons are hidden from screen readers, the title is plain text (no extra headings), and ok/search are announced as status. `State` accepts `emptyState` (kind, title, desc, action); the old `emptyText` still works but a test now requires the rich props everywhere. Unused empty-text keys removed from both locales.

- System → Installed: safe package removal. Each row has an action: **Remove** (only CLI tools and Mac apps installed on request, not used by any installed package, not pinned, no running service, and not used by MacPanel), **Manage in Apps** for catalog services, or a lock with the reason. The "used by MacPanel" list comes from one function, `protected_formulas()`, computed from code: Apps catalog formulas, database engines, PHP, mise, nginx/DNS/mkcert/Tailscale, Docker (colima, docker, compose, buildx, lima), cloudflared, git/uv, PHP extension build libraries, MacPanel's bundled formulas, and any binary the code references as `/opt/homebrew/(bin|opt)/<name>` or `shutil.which("<name>")` (bin symlinks resolved to their formula or cask); a test scans the code so new references are protected automatically. New `lab pkg remove <name> [--cask] [--dry-run|--yes] [--json]`: plan by default (what is removed, space freed from `du` of the keg/app, libraries that become orphaned from `brew uninstall --dry-run`, Brewfile lines), every check repeated from Homebrew at run time, `brew uninstall --formula|--cask` without `--force`/`--zap` and with `HOMEBREW_NO_AUTOREMOVE=1`; pinned packages are refused, never unpinned. After a successful uninstall the matching Brewfile line (`brew "x"`, `brew "owner/tap/x"`, `cask "x"`, exact name only) is removed with a `Brewfile.bak-<time>` backup and an atomic write. Libraries get a **Clean up unused libraries (N)** button: `lab pkg autoremove [--dry-run|--yes --expect <code>]` previews `brew autoremove --dry-run` with sizes, refuses when the list changed since the preview or contains a package MacPanel uses, and runs `brew linkage --test` on installed packages that used them. API: `POST /api/packages/remove/preview`, `/api/packages/remove`, `/api/packages/autoremove/preview`, `/api/packages/autoremove` (admin only, type-to-confirm + password step-up for the actions, audited as `pkg_remove`/`pkg_autoremove` with the package name; jobs clear the inventory cache when they finish).
- Updates: safer Homebrew upgrades after a real incident (a library upgrade broke a pinned database and silently upgraded ten other packages). Libraries used by a pinned package are upgraded together with a rebuilt version of that package (unpin, upgrade, pin again, always restored) or skipped with the reason ("used by mysql@8.4, which is pinned"); the same guard applies to the libraries a single formula pulls in. New read-only `lab update plan <target> [--json]` (`GET /api/updates/plan`) lists everything that will change from `brew upgrade --dry-run` (requested, dependents upgraded along, pins removed temporarily, services restarted, skipped) and is shown in the confirm dialog. After an upgrade: `HOMEBREW_NO_INSTALL_CLEANUP=1` during the upgrade, `brew linkage --test` on every installed dependent of what changed, broken ones repaired automatically (pinned ones reported loudly), `brew cleanup` only once linkage passes, and every started service that changed is restarted. The result is judged from installed versions and `brew outdated`, not only Homebrew's exit code: new job status `sebagian` (partial, `lab` exit code 3) next to ok/failed.
- Security fix: restarts in the update flow went through `brew services restart`, which rewrites the LaunchAgent from the formula and dropped the loopback-only plist for Mailpit (UI and SMTP became reachable from the LAN after a Mailpit update). All update restarts now use the same path as the Apps page (`services.restart_brew`, custom plists for Mailpit and Apache), and listen addresses are compared before and after: a service that widened from loopback is restored, and stopped if it stays open (job marked partial with a loud warning).
- Updates page: tabs named like the side menu (services and npm apps together under Apps), every row links to its page (Apps, Runtimes, Databases, System → Installed); the All count includes libraries, which appear as one summary row; the Libraries tab is a compact table (name, old → new, used by) with a separate Skipped part and reasons; the button states the number that will really be updated. Major versions no longer dead-end: CLI tools can be upgraded with a warning and release notes link (`allow_major` now also for formulas; `lab` limits it to tools), runtimes/databases/services show "Open in …" instead of a disabled button. Shorter texts and a one-line explanation of pins.
- System → Installed tab: every installed Homebrew formula and cask with version, type (apps/services, runtimes, tools, libraries; same classification as the update check), pin, used by, installed on request or automatically, and whether an update exists; search, type filter, pages. Read-only, cached 30 minutes (`GET /api/updates/inventory`, `lab update inventory [--json]`, computed from one `brew info --json=v2 --installed`).

- Security page (`#/keamanan`, System group): Active sessions (browser/OS from the User-Agent, tailnet device name resolved from the IP via the new read-only `lab tailscale devices`, IP, sign-in and last-active time, "This device" marker; sign out one session or all except this one, both step-up and audited as `session_revoke`/`session_revoke_others`; the current session can only end via Sign out), Sign-in history (90 days from the audit trail, filter by result: succeeded / failed password or 2FA / blocked / signed out, cursor pages of 25; admins see every account name tried, other roles only their own), Trusted devices (moved from Profile, which now links here; API unchanged), and Devices allowed to open the panel (admin, step-up: writes the nginx allowlist snippet atomically with a dated backup, runs `nginx -t` + reload and restores the old file on any failure; refuses an empty list or a list without the device making the request; loopback and this Mac mini are always allowed; when `panel.conf` still includes `tailnet_only.conf` the card shows Not enabled and Enable switches the include with the same safeguards; audited as `panel_access_set`/`panel_access_enable`). Sessions now store User-Agent and IP (new `sessions.ua`/`sessions.ip` columns), and login audit rows carry a short "Browser · OS" detail instead of raw User-Agents. New alerts (navbar and notifications): repeated failed sign-ins (5+ wrong passwords or 2FA codes in 15 minutes; important when a lockout refused attempts) and sign-in from a new device/IP (once per device per account, baseline seeded from past audit sign-ins so upgrading does not alert; shown 24 h or until "This was me"). Security API routes are never available through API tokens. The System page tab "Keamanan" is renamed "Firewall & port" to avoid two pages with the same name.

- Fix: large-file search could hang indefinitely (seen: 17+ min) when macOS showed a permission dialog for the Photos library; media libraries (`.photoslibrary`, Music, TV) are now skipped and the scan has a hard 90 s limit in its own thread, returning a partial result marked incomplete with the folder it was stuck on.

- Tests: matrices for worker/cron (138 cases), PHP per site (71), DB per engine (26) and backup per location (92). Fixes found by them: `lab php status` showed no version for sites on PHP 8.6; `lab site add --apache --php 8.6` was rejected; an unreadable or slow backup location (permission denied / EINTR) was treated as empty, so `backup list` dropped its catalog rows; `backup prune` crashed and `backup delete` showed a traceback on such a location. Known gap: `lab php default 8.6` is still rejected (the shell shim maps versions by hand), recorded as a strict xfail.

- Tests: service action matrix (every catalog service x start/stop/restart with fake launchctl/brew; fails on the old MySQL bug) and a sandboxed smoke test that runs every `lab` subcommand (212, on a fresh and an installed home) under `sandbox-exec` (no writes outside a temp dir, no network, no exec) with faked subprocesses; any uncaught Python exception fails `make check`. Fixes found by it: DB commands, `dbcfg` and `site cert` now stop with a clear message instead of a traceback when `db.env`/`tld` are missing; `redis info`/`scan` tolerate empty output.

- Fix: restarting/starting/stopping a Homebrew service (MySQL, PHP-FPM, Redis, ...) from the panel failed with `UnboundLocalError: manual` after the action had already run (regression from the Docker start/stop change; the Docker-only variables were defined only in the launchd branch). Regression test added.

- Disk analysis card shows the live free space (same number as the disk picker) with the free space at analysis time as a note, and tags results older than 6 hours, so the two numbers no longer look out of sync.

- Alerts are refreshed by a background warmer every 15 s (computed without holding the cache lock), so `/api/alerts` (navbar, Overview) answers from cache instead of waiting 5-9 s for the system summary, service list, hardware, network and exposure checks. `make deploy` signs the panel binary with the local "MacPanel Local Signing" certificate (`scripts/sign.sh`, never fails the build) so macOS file permissions (external disks, Downloads) survive redeploys. LaunchAgents for the panel, MariaDB, Colima and 9router no longer use `ProcessType=Background`: macOS ran them on efficiency cores with throttled I/O, making every `lab` call from the panel about 3.5x slower (`lab service list` 1.2 s vs 4.6 s, `lab mem top` 1.5 s vs 4.8 s).

- Load performance (audit): Updates check result is kept 30 minutes (`?fresh=1` on Check now and after upgrade/pin); Docker stats are only polled on the Containers tab, every 30 s (was every 15 s on any tab); backup locations poll every 60 s (was 10 s) so a USB HDD can sleep; backup info for the system summary and alerts is read with a 3 s limit in its own goroutine, keeping the last known value, so a slow or stuck backup disk no longer blocks `/api/system` and `/api/alerts` (shown as "not read yet", no false "no backup" alert).

- Navbar Reload button (Shift+R): re-runs every data hook on the current page (useLoad, usePoll, shared polls) without a browser refresh; old data stays visible, the icon spins, the tooltip shows the last update time; one stuck source is capped at 20 s.
- Docker page: Stop Docker button in the status row with a dialog listing running containers; start and stop now run as background jobs (`POST /api/docker/power`) instead of a request bound by the 120 s limit. Docker settings (autostart, data location) moved below the content.

- Space and memory loads faster: internal folder usage (`du`, ~20 s) is no longer run on every page open. `GET /api/sys/disk` returns the saved result instantly (`lab sys disk --cached`, free space read live) and shows when it was counted; Recount runs as a background job (`POST /api/sys/disk/recount`). `du` per folder now runs in parallel (~20 s to ~13 s).

- Docker data location: card on the Docker page and `lab docker location status|move|forget-backup` to keep the Colima data disk on Internal or a mounted external APFS disk (targets from the live volume list; exFAT, read-only, and short-space disks shown with a reason). Move is a background job: stop Docker, copy, byte compare, switch (symlink for external), start, check containers; rolls back if Docker fails to start; the old location is kept as a backup that is only deleted on request (typed confirmation, step-up).

- Space and memory layout: one focus per disk choice (All = capacity overview with View contents + memory; Internal = folder usage + cleanup + memory; external = one disk card). External disk card has a capacity summary and Folders / Large files tabs instead of one long stacked list; shared usage rows with share of used space; large files show the file name first with folder and age below, fixed size column, icon copy button (disabled for masked names, one footnote), phone layout gives names a full line.

- Space and memory: disk picker (All disks, Internal, and each mounted external disk, built from the live volume list). External disks get a card with usage per top-level folder and large files from one saved background scan (`lab sys vol scan|last`, `GET /api/sys/vol`, `POST /api/sys/vol/scan`, read only, 180 s limit, mount validated against mounted external disks). Internal-only tools (folder usage, home large files, cleanup, memory) show under All and Internal; the mounted-disks card shows under All.

- Alerts: the header button is now a proper dropdown (bell, always visible, badge red for important and amber for attention only) with All/Important/Attention tabs, rows linking to the related page, an "All clear" empty state, the notification destination line, and a link to notification settings. The alerts card on Overview is removed.

- Load error state: one row with the icon in a tinted circle, title and message (shown as a sentence), and a "Try again" button on the right with an icon; light red background instead of a bare red outline. On narrow screens the button drops under the text.

- Overview quick access: no scrollbar; it uses the same scroller as tab rows (fade on the side that has more, arrow buttons for mouse, vertical wheel scrolls the row).

- Overview: quick access moved from the bottom to directly under the status banner, as one compact row (icon, name, short status; description in the tooltip). When the row does not fit it scrolls sideways instead of wrapping.

- Power layout: Monitor power card leads with the total in large type and one block per component (watts and share), the bar and a one-line note under it, and titled charts ("System power", "Power per chip component (own scale)"). In Overview the breakdown is a "System power" tile in the Machine health grid after Fan, without a status chip and not counted in the health verdict, instead of a strip stuck under the grid.

- Power: CPU, GPU, Neural Engine, and RAM power from macmon are stored (new `hw` columns `pow_cpu`, `pow_gpu`, `pow_ane`, `pow_ram`, two decimals) and shown as a breakdown with "Other" (system power without its own sensor) in the Machine health card and the Monitor power card, which now spans the full width with a per-component chart on its own scale. `lab sys hw` adds `cpu`, `gpu`, `ane`, `ram` to `power`.

- Layout on wide screens: grids inside the page (overview cards, tiles, two-column sections) now follow the width of the content area with container queries instead of the window width. The content area is capped, so on wide windows the old rule picked four narrow overview cards and their labels wrapped and collided. Content area widened from 1240 to 1440 px; overview cards stay two columns with details; card details drop to one column when the card is narrow; the ring in the Disk card no longer shrinks.

- Monitor: the extra disks history lists one disk per row (details left, chart right) instead of a grid that left an empty column with only a few disks; on phones the chart drops below the details.

- Overview: the Memory card lists the three processes using the most memory (RSS), taken from the same `ps` call as the busiest-CPU list (`/api/system` gains `top_mem`).

- Overview: the CPU card shows 1/5/15 minute load with a state against the core count and the three busiest processes; the Network card shows totals and peak for the last hour with a chart. Card charts stretch to the full card width and sit at the bottom, so cards side by side no longer leave an empty gap. On phones the cards stack in one column.

- Overview: the Memory card shows a breakdown like Activity Monitor (apps, wired, compressed, file cache), swap used of total, and memory pressure. Values that cannot be read stay hidden instead of showing 0. `/api/system` gains `mem_detail`.

- Appearance: three new styles, Studio (warm grey tool body, one signal orange, pressed-key navigation), Terakota (sogan-brown sidebar, clay accent, Plus Jakarta Sans) and Laut Malam (navy and brass, monospaced numbers). All text pairs checked at 4.5:1 or better in light and dark.
- Technical Paper (dark): the sidebar edge, top bar, and section rules used full ink (near white) and looked like a bright white frame; they now use a muted rule colour.
- Activity: admins can delete process history (one entry with the trash icon, or in bulk: all failed, or all finished) and trim the audit log before a chosen date. Both need re-verification and are recorded (`job_delete`, `job_delete_many`, `audit_prune`). Queued or running processes are never deleted. Audit entries are not deletable one by one: trimming always cuts from the oldest end and moves the anchor, so `VerifyAudit` stays valid, and the newest entry is always kept.
- Websites: a Docker app removed while its site was paused left `<name>.conf.disabled` behind; after reinstalling, the site showed twice (active and paused), the header count was off by one, and other tabs (PHP, Static, Custom, Paused) showed ghost rows because the two rows shared a React key. Removing an app now also removes a paused site, `addsite.sh --remove` deletes the `.disabled` file too, creating a site refuses while a paused one of the same name exists, the list ignores a leftover `.disabled` beside an active `.conf`, and rows are keyed by name and state. `lab site list` labels paused sites instead of printing the raw file name.
- Updates: npm apps (9Router) can be upgraded across a major version from the Updates page, including a 0.x minor bump such as 0.5 to 0.6, which was refused outright. The dialog warns and asks to read the release notes; the app's data folder is backed up first (SQLite through the backup API, rebuildable `runtime`/`logs` skipped), and if the app is unhealthy after the restart the service is stopped and both the package and the data are restored. `lab update apply npm:<app> --allow-major`; the panel only accepts `allow_major` for npm targets.
- Docker apps: retrying a failed install is allowed again. A build that failed left the app folder with no containers, which the status reported as "stopped", so the next install was refused as "already installed" even though the failure message said to run it again.
- Docker app ScopeWeaver: install no longer fails every retry with "Turbopack is not supported on this platform (linux/arm64)". On a flaky network npm silently skips optional packages it cannot download (the Next.js native SWC binary), and that broken `npm ci` layer was cached, so every retry reused it. The patched `RUN npm ci` now also checks the binary is present, so a skipped download fails that step and the retry downloads again.
- WARP outbound IP check: each route is retried once after a 2 s pause and both routes run in parallel (still inside the 45 s budget). A route that fails no longer shows the red "Real IP not hidden"; it shows "Can't tell" with the reason (for example "timed out (curl 28)"). The WARP network occasionally stalls for a few seconds, which made a single check fail.
- Fixed: right after signing in, the profile button in the top bar showed "?" with an empty name until the page was reloaded. The sign-in path read `/api/me` on its own and skipped the name and avatar; page load and sign-in now share one `applyMe`, and signing out (or an expired session) clears the previous account's profile.
- Monitor: extra disks moved out of the Disk usage card into their own full-width "Extra disks" card with the disks side by side (stacked on a phone). The Disk usage card had grown about twice as tall as the Load card next to it, leaving that card half empty.
- Monitoring made complete for extra disks and load. Extra disks (USB, Thunderbolt, network; read from the system, no hard-coded names) now have a usage history: sampled every 5 minutes into a new `volm` table, kept 7 days, returned as `vols` by `GET /api/metrics` (each with `points`, `last_t`, `mounted`), and drawn in Monitor with a 0 to 100% sparkline and an up/down note for the selected range; an unplugged disk stays visible as "Not connected" with its last-seen time. New alerts: extra disk 90% full (important at 95%; read-only volumes and disk images are skipped), disk that disappeared (warning for 1 hour, then clears itself; never raised when the disk list itself could not be read), and SMART "Failing" on any disk (`lab sys volumes` now reports `smart`). New charts in Monitor > Hardware from data macmon already provided: CPU performance/efficiency core load and GPU load, and combined disk read/write rate (`lab sys hw` returns `use` and `io`; five new nullable columns in `hw`, added by an idempotent migration). Memory and air-inside-case temperature, which were stored but never drawn, are now lines in the temperature chart when their sensor has data. Not possible: temperature and health of USB disks, because macOS reports `SMART Status: Not Supported` for them; the panel says so instead of guessing.
- WARP system proxy guard: an outage is now visible. The guard records when it turned the system proxy off and when it came back (`last_off` in the state file, also returned by `lab warp status`), logs the return with the duration and whether something other than the guard turned it on, and drops a stale pending restore. The panel raises a warning alert on every page while the proxy is off (`warp.autooff`, read from the state file without spawning a process) and, for 6 hours after it returns, tells the user to restart apps that were open meanwhile (browsers keep direct connections).
- Sistem > Proxy, Docker apps card: a catalog app that is no longer installed (ScopeWeaver after removal) is not listed any more; `lab warp app status` returns only installed catalog apps plus detected Compose projects, sorted by name, and a `docker` flag. The card says "Docker is not running" instead of an unexplained empty list, and gets search plus paging (5 rows, `features/warp/AppProxyList.tsx`).
- Performance: `lab service list` is read once and shared by `GET /api/services` and `GET /api/alerts` (5 s cache, single flight, dropped as soon as any mutating action finishes via `App.MutGen`), so a page no longer starts two lab processes (about 1 s each). New `server/scripts/pg-stale-pid-guard.sh` (LaunchAgent every 60 s): after a power cut PostgreSQL refuses to start when `postmaster.pid` points at a PID reused by another process; the guard moves the file to `postmaster.pid.stale.<time>` (never deletes, keeps 5) and restarts the service, only when no postgres runs for that data dir.
- UI/UX audit of all 16 pages (real browser, 1280 and 390 px, ID and EN, dark and light). Fixed: Overview headline no longer says "All services are running" when optional services are switched off (now "Core services are running" plus which optional ones are off; logic in `features/overview/hero.ts`); Disk card says "used of {total}". Sistem > Keamanan shows readable SSH states instead of raw `no`; Activity shows readable action names (87 audit codes in ID and EN, raw code kept small, a test fails when the server adds a code without a label); two server texts that leaked Indonesian into the English UI (disk forecast reasons, legacy backup note) are translated. Tables on phones: Website, Backup list, Activity, Firewall, listening ports, processes and the Pantau tables become stacked cards (`tbl-stack`, labels via `data-label`, guard test) so the action buttons are no longer hidden off-screen. Tab strips get left/right arrows for mouse users. The Docker page can start Docker itself. Website > General shows a summary (status, kind, PHP, folder, certificate); 3xx redirects are neutral grey instead of green. Backup: removed the duplicate internal-disk warning and said why "Use this location" is disabled. Theme labels clarified. Modal no longer steals focus when its parent re-renders and returns focus to the opener. Touch: checkbox 24 px with 44 px labels, language select 44 px. Runtime/Updates spacing. New: database sizes (`lab db sizes`, `GET /api/db/sizes`), last sign-in and active sessions per account (`last_login`, `sessions` in `GET /api/accounts`). Performance: services, alerts, system and metrics are fetched once and shared (`sharedPoll.ts`): Overview no longer asks for alerts twice and page changes show cached data at once instead of waiting about 1 s for `/api/services`; the cache is cleared on sign-out.
- Backup browser rebuilt. Fixed: after clicking a folder the old rows stayed on screen for ~2 s with the new address, so a second click opened `MacPanel/MacPanel` (empty) and Extract targeted a wrong path; results are now tied to the requested folder, a skeleton shows while loading, and late responses are dropped. The window now says which disk and full path the archive is on (copy button), its size and file count; rows show size (folders = recursive total) and modified date; clickable breadcrumb, search, pages of 10, a clear empty/missing/truncated state, and a result panel with the extraction folder and a note that it is on the Mac mini. Reading an archive is now indexed once (`~/.config/macminiops/backup-index`, 0700/0600, rebuilt automatically when the archive changes, dropped when the backup is deleted): the first read of a 1.3 GB archive takes ~4 s, every click after that ~0.1 s (was ~2.2 s per click). Extract now uses Python `tarfile` with exact (literal) matching and the `data` safety filter instead of `bsdtar`, which treated `[id]`, `*` and `?` as globs: names such as `(main)` and `[id]` can now be browsed and extracted (221 entries in the real archive were rejected before); a semicolon, dollar sign, backtick, pipe, angle brackets, backslash, double quote, asterisk, question mark and a leading dash are still refused (entries are flagged, not hidden). `._*` AppleDouble files are hidden from listings. Errors keep their cause ("archive not available, its disk may be unplugged" instead of a generic 502). Location card and backup rows now show the full backup folder path; a line says where new backups are saved. `lab backup ls` output gained `size`, `mtime`, `ok`, `truncated`, `missing`, `archive`; `lab backup list` and `loc list` gained `path`.
- Backup (found by testing on a real mounted disk): the copy to an external disk failed because the macOS `rsync` (openrsync) rejects `--chmod`; copy permissions are now narrowed with `chmod` after the copy (openrsync copies source modes and ignores `umask`), so a backup on an APFS/HFS+ disk is `700`/`600`. Disk names are matched as fixed strings, not regex. `lab backup loc list` no longer scans disks (the panel polls it). Disks whose name has characters the server rejects (e.g. parentheses) are listed as not supported instead of selectable. New: "Remove from list" button / `lab backup loc forget` / `POST /api/backups/location/forget` to drop an unplugged disk from the catalog without touching it.
- Backup: ONE backup location that can be chosen (new "Backup location" card). The list of disks is read from the system (`mount` + `diskutil`), no disk name is hard-coded: internal disk plus every external disk that is plugged in, with format and free space; exFAT/FAT/NTFS (no file permissions) and read-only disks are flagged. Backups are assembled on the internal disk and copied to the chosen disk with checksum verification. A catalog keeps the backups of an unplugged disk in the list marked "Not found"; a scheduled backup with the disk missing is skipped with a warning and runs by itself when the disk is plugged in (`StartOnMount` agent, only if one is due); a manual run fails loudly. Changing the location leaves old backups in place; "Move to the location in use" copies, verifies and then deletes the source. Retention only applies to the location in use. Choosing a location turns the old offsite copy off. New: `lab backup loc list|set|move`, `GET /api/backups/locations`, `POST /api/backups/location`, `POST /api/backups/move`; the overview warns when the location is missing.
- Backup: `backup.sh` takes a lock so the 02:30 job and the plug-in trigger cannot overlap; `lab backup dest clear` no longer wipes the active location.
- WARP system-proxy guard no longer switches the system proxy off on every short WARP hiccup. WARP's local proxy briefly refuses connections whenever its MASQUE/QUIC tunnel restarts (observed 2-6 s, several times a day) and the old guard acted after two checks 3 s apart. It now waits 45 s of continuous failure, then turns the proxy off, keeps running, and turns it back on automatically once WARP has served steadily for 30 s (up to 12 h). Turning the proxy off yourself, disconnecting WARP, or uninstalling cancels the automatic restore. The guard also writes its events to `~/Library/Logs/macminiops-warp-guard.log` (before, it removed itself before it could log, and wrote an "ok" line every 15 s). The WARP card shows when the guard turned the proxy off.
- UI audit (24 pages x id/en x desktop/390 px, 95 measurements): fixed the 80 px horizontal overflow on Space and memory (Maintenance rows now wrap long status text), Documentation contents buttons and the header profile button are 44 px on phones, the "empty categories" summary is 44 px.
- i18n: PHP versions without their own description key (e.g. a new PHP) use the translated text instead of the Indonesian server text; the offsite backup error is translated (new `err.backup.0`, guarded by `serverText.test.ts`); the ini/MySQL validators say `0 / 1` instead of Indonesian "0 atau 1" inside English UI.
- Build: `make race` now passes `-timeout 30m`. The `internal/server` package takes about 10 minutes under `-race` (565 s, 580 s, 594 s, 597 s over the last releases) and hit Go's default 10 minute limit without any failing test.
- UI: the Scheduled jobs (LaunchAgents) list is now paged (8 rows) with a search box; protected and undecided jobs are folded by default behind a button that states their count (previously all 27 rows were shown at once).
- `lab clean apps scan|last|remove` and an **Applications** card (phase 2): moves user-owned macOS apps to the Trash without sudo, together with `Caches`, `Saved Application State`, `HTTPStorages` and `WebKit` of the same bundle id. `Application Support`, `Preferences`, `Containers` and same-label LaunchAgents are kept and listed. Locked rows (never selectable): not user-owned or parent not writable (App Store), `com.apple.*`, apps this machine depends on (for example Tailscale and Cloudflare), running apps, unreadable process list, unreadable `Info.plist`. Ids only from the client; `remove` rescans and re-checks (symlink, bundle id, running) right before a rename; reported bytes exclude anything that failed to move; max 10 per run. `GET /api/clean/apps`, `POST /api/clean/apps/scan` (job), `POST /api/clean/apps/remove` (admin, step-up, job, audited).
- Skip reasons `app_unknown`, `app_protected`, `app_root`, `app_procs`, `app_running`.
- `lab clean agents scan|disable|trash` and a **Scheduled jobs (LaunchAgents)** card: user LaunchAgents whose absolute program path no longer exists. Plists that cannot be judged (no program, relative path, unreadable) are "cannot tell" and never touched; `com.macminiops.*` and `com.apple.*` are protected. `disable` = `launchctl bootout` + rename to `.plist.disabled` (reversible); `trash` = bootout + move to `~/.Trash`. Ids only from the client, re-check before acting (symlink, program still missing). `GET /api/clean/optimize`, `POST /api/clean/agents/act` (admin, step-up, job, audited).
- `lab clean optimize scan|run` and a **Maintenance** card: `op:saved-state` (`*.savedState` unchanged >= 30 days, skipped for running apps or an unreadable process list) and `op:ql-cache` (`qlmanage -r cache`, reports the real before/after difference, including 0). Tasks needing sudo or the network are deliberately excluded. `POST /api/clean/optimize/run` (admin, step-up, job).
- Skip reasons `agent_unknown`, `agent_protected`; new strings `system.cl.selN`.
- `lab clean purge scan|last|run` and a **Project dependencies** card in System > Space and memory: removes `node_modules` / `vendor` of inactive projects. Deletable only when ALL hold (unsure = not met): a lockfile exists; not served by nginx (`root`/`alias` incl. disabled sites, all of `~/MacPanel`; unreadable config = everything served); no process cwd inside the project (`lsof`; unreadable = everything in use; a cwd at a parent such as `~` does not block); no change for 30 days (project dir, top-level entries, lockfile, `.git`). The client sends ids only; `run` rescans, acts only on eligible ids and re-checks (symlink, under home, name, manifest, lockfile) right before a permanent delete of the dependency folder; symlinks inside are unlinked, never followed. Ineligible rows are listed with a written reason and cannot be ticked. `GET /api/clean/purge`, `POST /api/clean/purge/scan` (job), `POST /api/clean/purge/run` (admin, step-up, job, audited). Deleted folders are struck from the saved search result so the list never shows them as removable.
- Cleanup skip reasons `bad_id`, `gone`, `changed` now read "item" instead of "installer"; new reasons `served`, `running`, `procs`, `nolock`, `recent`.
- Tests: `conftest.py` also isolates the large-files and purge result files from the real config directory.
- `lab clean large scan|last` and a **Large files** card in System > Space and memory: the biggest files (>= 200 MB, top 50) in the home folder, read-only (nothing is deleted or moved). Sizes use allocated blocks (sparse files are not inflated); `~/Library`, the Trash, symlinks and other devices are skipped; a 60 s limit marks the result incomplete instead of pretending; folders macOS refuses are reported. `GET /api/clean/large`, `POST /api/clean/large/scan` (admin, runs as a job). Rows whose name was masked by the server secret filter (`[disamarkan]`) have no Copy path button, so a wrong path is never copied.
- UI fix: a network error loading the installers, cleanup history, history storage and large files cards is now shown as "could not be read" (the check compared against `undefined`, but the loader's empty state is `null`).
- Activity: new **History storage** card (rows, oldest date, retention and database size for audit, jobs, metrics, network, connection quality and hardware tables). The automatic trimming already existed (audit 365 d, jobs 90 d, the rest 7 d) but was invisible and fixed; the audit and job retention are now settings (`retention.audit_days` 90-3650, `retention.jobs_days` 7-3650). A missing, non-numeric or out-of-range value falls back to the default, never to something that deletes more. `GET /api/history/storage`, `POST /api/history/retention` (admin, step-up, audited as `retention_set`, optional `apply_now` that trims immediately and reports how many rows went; running/queued jobs and the minimum row counts are never trimmed). Shortening with "Delete now" asks for typed confirmation in the UI.
- UI: the card's table fits a phone without sideways scrolling (the global `.tbl` min-width of 680-720 px is disabled for it), keeping the "Kept for" column visible.

- `lab clean installers scan|trash` and the **Old installers** card: lists `.dmg/.pkg/.mpkg/.iso/.xip` in `~/Downloads` and `~/Desktop` (two levels) and moves the selected ones to the Trash with `rename` (never copy-then-delete, never a permanent delete). Clients send only `in:<12 hex>` ids (hash of the relative path), never paths; `trash` re-scans and acts only on ids present in the fresh scan, then re-checks (not a symlink, still under the real root) right before the move. Symlinks, hidden files and files changed within 10 minutes are skipped; an unreadable root (macOS permission) is reported instead of looking empty. `GET /api/clean/installers`, `POST /api/clean/installers/trash` (job, step-up, 1-80 unique ids).
- History no longer stores raw ids: anything that is not a well-formed entry id (a path, `..`, spaces) is recorded as "(id tidak sah)", for `clean run` as well as installers.
- UI: the installers confirm dialog says the files go to the Trash (it had reused the cache-cleanup sentence) and shows "+N more" past 8 names; the System page description now lists installers.

- `lab clean whitelist list|add|remove` and the panel **Protect** button: a protected entry is never cleaned (preview, apply, "select all" and totals all skip it) even when named directly. Fail-closed: a corrupt, unreadable, oversized or malformed `clean-whitelist.json` stops cleanup with a clear alert instead of being read as empty. Written 0600, atomic. `POST /api/clean/whitelist` (adding needs no step-up, removing does), `GET /api/clean/whitelist`, audited as `clean_protect`/`clean_unprotect`. The panel uses the live list, so a click applies immediately without re-analysing.
- `lab clean history` and the **Cleanup history** card: every real run is recorded (ids, bytes, skip codes; never paths; previews are not), newest first, last 200, paged 5 rows at a time, with the total freed. A failed history write never fails the cleanup. `GET /api/clean/history`.
- Deletion safeguards in `clean_entry`: an entry folder at the disk root, equal to the home folder or fewer than 4 path components deep is refused before `entry_size` (and in previews), for every path-based kind including `tree`; each child is re-checked as a direct child of the entry folder right before removal.
- Skip reasons now carry a stable `code` + `args` (`protected`, `busy`, `need_careful`, ...), translated en/id in the UI with the Indonesian text as the fallback; a test pins the code list to `clean.py` and both dictionaries.
- Fix: the panel never sent `--confirm-careful` for the static Careful entry `docker-build-all` (only `bk:`/`cx:` folders were recognised), so its Delete button silently skipped; the id list is now pinned to the catalog by a test.
- Fix: the Python tests wrote the machine's real `clean-history`/`clean-scan` files; an autouse fixture now isolates them.
- UI: the size column no longer collides with the new button ("≥ 0 B (partly unreadable)" wraps), the Protect button keeps one width in both states so sizes stay aligned, and on phones the size column is capped so the label keeps its width.

- Docker stop/restart dialog now lists what goes down with it (running containers grouped by Compose project, plus the nginx sites that proxy to those projects' loopback ports, read from the compose files so it also works while Docker is stopped), paged 5 rows at a time via the shared `useListView`/`Pager`; a failed or malformed read degrades to a plain notice instead of blocking the stop or showing "undefined". New read-only `GET /api/docker/dependents`.
- Alerts: a proxy site whose upstream port belongs to a compose project while Docker is stopped now raises a `site.docker` warning ("waiting for Docker", with the project and a link to the Docker page) instead of a Critical server error. A failing site while Docker runs, a non-compose site, a PHP/static site, a paused site and an uninstalled Docker keep the old Critical behaviour (all covered by tests; `ComputeAlerts` gained variadic `AlertOpt`, so existing callers are unchanged).
- i18n: the 11 built-in catalog apps' descriptions and notes, and every `WriteError` message in `internal/docker`, are translated through stable keys (`docker.app.<id>.d/.n`, `err.docker.N`); a vitest scans the Go sources so a new unregistered message fails the build. App search now matches both the UI language and the original text. The Overview alert "View" link no longer exposes the raw Indonesian server title to screen readers in English.

- `lab clean`: two new catalog entries after studying Mole (tw93/Mole, GPL-3.0; concepts only, no code copied). "All Docker build cache" (careful tier, `docker builder prune -a -f`; images, containers and volumes are never touched) covers what the existing 7-day `docker-prune` entry cannot reach, and "Old Homebrew package versions" (`brew cleanup`, no `--prune=all`/`autoremove`). Sizes come from `docker system df` and `brew cleanup -n`; an unreadable measurement is flagged as incomplete instead of reported as 0. The Careful card now shows the translated name, reason and cost for non-folder entries instead of the raw id and an empty "age · empty" line. Preview on the real system matched manual measurements (5.224 GB, 306.6 MB); the destructive run is left to the user from the panel.

- Global local domain suffix (default `.lab`): one setting under Settings, Local domain, backed by `server/tld`, that nginx, mkcert certificates, dnsmasq, the panel origin, Docker app templates, the proxy bypass list and every UI/guide text now read. New `lab domain status|check|set|finish|rollback`. Changing it is a three-step wizard (choose, review, confirm by retyping the suffix and entering the sudo password, sent over stdin through the shared `core.RunSudo`). `set` backs everything up, reissues certificates (keeping wildcard names), rewrites nginx/dnsmasq/resolver, serves old and new names side by side until `finish`, and restores every file if any step fails; `rollback` restores the backup while the transition is open. Reserved (`.local`, `.localhost`), public and HSTS-preloaded suffixes are rejected; `.corp`/`.lan`-style and custom suffixes need an explicit risk acknowledgement. `.env` files, cron/worker jobs and Docker apps that mention the old name are reported by file/key/job name only (values are never read) and never edited. Tested with 72 Python sandbox tests (mutation-checked), Go handler tests, a jsdom wizard test, and a real run against copies of the actual nginx/certificate/dnsmasq files with the real `nginx -t` and `mkcert`; not yet run on the live system because it needs sudo.
- Docs in two languages: the guide ships as `docs/guide/en/*.md` next to the Indonesian chapters (`guide.sh check` enforces one-to-one chapters), `/api/docs?lang=` serves the UI language with an Indonesian fallback and a note, and search follows the UI language. Server findings (hardware, network, exposure) carry a stable `code` plus `args` and are translated in the UI; a test guarantees every code has both translations.
- UI: the header "Processes" button was shorter than its neighbours because its wrapper `div.proc` was not a flex container (the button stayed at the 36 px minimum while neighbours stretched to 44 px); fixed and guarded by a test. The header no longer overflows between 761 and 1099 px (text buttons collapse to icons), and the docs chapter chips scroll in one row on phones.

- UI: Workers and cron page polish. The command column showed a globe icon and a long Homebrew path for PHP tasks (the type was never detected from an absolute binary path); it now shows the real type icon and a short command such as `php artisan schedule:run` (full path in the tooltip). The Laravel suggestions card moved below the task list, optional "create anyway" actions became quiet ghost buttons ("Create manually") aligned with their status chip, the project column no longer wraps "PHP 8.3", and on narrow screens each project stacks as a block instead of scrolling sideways. The log dialog now has a 16 px gap above its buttons.
- UI: the "PHP and runtimes" menu is now simply "Runtimes" (guide and hints updated).

- Header "Processes" button with a badge for queued/running jobs and a tabbed popover (All, Running, Queued, Done, Failed, Timeout, each with a count; interrupted jobs count as Failed). Opens on Running/Queued when any exist, lists the latest 50 jobs plus every active one, refreshes every 3 s while open, rows open the same detail dialog as Activity (now a shared component), keyboard-operable.
- Fix: job output was cut at 256 KB from the start, so a long image pull (one install took 828 s) lost its final result lines. The buffer now compacts per-layer progress while writing and, if still too large, keeps the beginning and the end.

- Laravel suggestions in Workers and cron: `lab laravel detect` (read-only) finds Laravel projects served by nginx and reports, per project, whether a scheduler (`schedule:run` every minute) and a queue worker make sense, from the code itself: scheduled tasks in `Kernel.php` / `routes/console.php` (comments ignored), `QUEUE_CONNECTION` (the only `.env` value read) and whether any code dispatches jobs; Horizon is detected from composer.json. New `GET /api/laravel` and a **Laravel projects** card with one-click, confirm-first creation through the existing `POST /api/tasks/{kind}`. Nothing is created automatically.

- Background processes with a queue and history. Long actions (install/remove Docker apps, PHP and runtimes, backups, updates, DB version switch, deploy) already ran server-side; now their state is no longer lost when the page reloads: the process tray (bottom right) re-adopts every queued or running job from `GET /api/jobs/active` (also from another tab or device), shows a readable name, elapsed time (server clock offset) and the latest output line live (output is flushed every 2 s while running), and links to Activity. Long actions share one lock, so a second action now shows **Queued** (new status `antre`) until it really starts instead of a false "running". Jobs record `started` and `ended`; Activity > "Processes and history" is a table with duration and a Details dialog (full output, wait time, exit code, copy). Docker pull progress is compacted to one line per layer (a single install was ~260 KB). `GET /api/jobs` no longer ships job output per row (use `GET /api/jobs/{id}`); an interrupted job explains that the panel restarted.

- Table wrapper no longer capped at 100% width (the negative side margins were ignored, so every table ended short of the card edge on the right). Docker install dialog: version list rows keep their top and bottom padding inside the bordered box.

- Table row hover highlight now has horizontal padding on the first and last cell (all tables), so text and buttons no longer touch the edge of the highlight.

- Docker app list is now a table (name and description, status, category, RAM estimate, actions) with search, one-row category tabs that scroll sideways, and pagination (8 per page), same pattern as the Websites list; on phones each row stacks. The Docker page now opens on the Apps tab instead of Containers.

- Docker app catalog, store style: search, category filters, installed view, RAM estimate per app (an estimate, not a measurement), and notes shown after install. Nine curated ready-made apps join ScopeWeaver: Uptime Kuma, Gitea, Mailpit, pgAdmin, phpMyAdmin, Redis Insight, Vaultwarden, n8n, AdGuard Home, and RustFS as the S3 option. Nothing runs until Install is pressed. New manifest kind `image` (pinned tags, bundled compose template, random secrets, install with `--pull missing`, `--rmi all` on full removal); a manifest can set `open_path` for apps whose root is not the UI. Apps that need `docker.sock` (Portainer, Dozzle) are intentionally absent: panel policy rejects that mount. MinIO is absent because its official image was withdrawn.
- Extra catalog sources from Git (`lab docker app source add|list|sync|remove`, card in the Apps tab). Content is third-party, so it is constrained hard: https only, no credentials or raw IPs, image kind only (no build, no patches), ids and ports restricted, size and count limits, `.git` removed after clone (no hooks), cannot shadow built-in apps, compose still goes through the panel security policy, and installing needs an explicit review (`lab docker app inspect`, `--accept-unverified`). Found by mutation testing: Python `$` accepts a trailing newline, so ids, env lines and tags now use `\Z`.
- `wait_http` now treats HTTP 4xx as alive (apps answering 401/404 before first setup were reported as down).

- Encrypted DNS (`lab doh`, Proxy tab card): some operators intercept plain DNS on port 53 and redirect it to their own resolver even when you ask 1.1.1.1; the WARP proxy mode resolves names through the system resolver, so names were intercepted too. The card installs a local DNS-over-HTTPS chain (dnscrypt-proxy on 127.0.0.1:5053, then the existing dnsmasq, then macOS), with Cloudflare, Quad9 or Google as provider. One sudo step (restart dnsmasq, password over stdin); system DNS is only changed after the chain answers and `*.lab` still resolves, any failure rolls everything back; dnsmasq falls back to the provider's plain DNS (strict-order) so a reboot before login keeps the internet and Tailscale up; a guard restores the original DNS if the chain dies; turning off needs no password and restores every service exactly. `lab doh test` compares the resolver seen through plain DNS and through DoH (different means intercepted).

- Proxy tab: system-proxy limits now mention the WebRTC Network Limiter extension (shown to hide WebRTC in Chrome), readable time zone, and that third-party DNS tests are inconclusive.

- **Proxy sources: WARP, Tor, your own VPS (SSH), custom proxy.** New `lab egress status|add|start|stop|remove|use|test|install-tool` + `GET/POST /api/egress...` and a "Proxy sources" card. Every source exposes one loopback port; the *active* source feeds the macOS system proxy, its guard (which now watches the active source instead of only WARP) and the Docker app switches. Tor runs as a launchd agent (`SocksPort 127.0.0.1`, ready only at Bootstrapped 100% because the port opens before circuits exist); a custom proxy with a login goes through a local `gost` forwarder so the login lives only in a 0600 file (never in argv, registry, status, or containers); the VPS tunnel pins the host key (the user pastes the fingerprint, `ssh-keyscan` must match, `StrictHostKeyChecking=yes` + dedicated `known_hosts`) and never reads the private key. Free public proxies are deliberately not offered. Verified for real: Tor (listener on loopback only, exit IP differs from the modem IP and `check.torproject.org` says IsTor), custom proxy with login (upstream 407 without login; password found nowhere on disk or in argv), pin accept/reject with the real `ssh-keyscan`/`ssh-keygen`. NOT verified: an SSH tunnel to a real VPS.
- **Proxy tab: any Docker Compose project.** `lab warp app status|on|off <project>` now also lists and controls Compose projects that were not installed through the panel (discovered live from container labels, flagged "from outside the panel"). The compose file is never modified: the panel writes `~/.config/macminiops/warp-compose/<project>.yaml` (0600, only our values and validated service names; `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY`/`NO_PROXY`, since the WARP port speaks both HTTP and SOCKS5) and runs `docker compose up -d --no-build --no-deps <running services>` with the original files plus the override; off recreates with the original files only, so a user's own proxy env comes back exactly. Fix found by the real test: the recreated containers' `config_files` label includes our override, which made "off" a no-op. Verified on real Docker: containers exit through the WARP IP, not the modem IP; off restores the original env. Compose files must be inside the user's home and not symlinks; the API id regex now allows `_` (compose project names).
- Proxy tab: the system-proxy card is no longer titled "Chrome and Safari" (any app that follows the macOS proxy settings is covered); it now lists who follows it and who does not.

- Proxy tab: the system-proxy card now states its limits (WebRTC/UDP and apps with their own proxy are not covered; full WARP mode cuts Tailscale, tested twice incl. a `tailscale.com` host exclusion).
- **Proxy tab, part 2: Docker apps and install/uninstall.** `lab warp app status|on|off <app>` + `GET/POST /api/warp/apps`: ScopeWeaver deliberately ignores `HTTP_PROXY` and keeps a "global egress proxy" row in its own PostgreSQL `settings` table (read at start), so the panel writes that one row (only the exact pattern `socks5://host.docker.internal:<port>`, `fullmatch`, fixed SQL) and restarts the app container; a pre-existing user proxy is saved and restored, and turning off never touches a proxy that is not ours. Turning on requires WARP in proxy mode and a container-side reachability probe (verified on the real Docker: the container reaches the WARP SOCKS5 server and gets `05 00`). `lab warp install|uninstall [--password-stdin]` + `POST /api/warp/install|uninstall`: brew fetch (checksum) -> signature must be Cloudflare -> one `sudo installer` step -> register -> mode `proxy`, never connecting (a fresh install defaults to the full tunnel that cuts Tailscale); uninstall restores the system proxy, disconnects, deletes the registration, then runs Cloudflare's official `warp-updater --uninstall-teardown`. The sudo password limiter moved to `core.SudoPass` so firewall-helper and WARP installs share one budget.
- **Proxy tab (System > Proxy): Cloudflare WARP.** New `lab warp status|connect|disconnect|mode|ip|sysproxy|guard`, endpoints `GET /api/warp`, `POST /api/warp/{connect,disconnect,mode,sysproxy,ip}` and a three-card UI. Full-tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) are refused in both the panel and `lab`: measured on the Mac mini, they cut Tailscale (UDP false, node offline) while the `proxy` mode (SOCKS5 127.0.0.1:40000) leaves it untouched. The system-proxy switch (default off) sets the macOS SOCKS proxy on every enabled network service with a bypass list (`*.lab`, LAN, tailnet, localhost), saves the previous per-service proxy and bypass list and restores them exactly on off (verified on the real machine, including the quirk that setting a proxy address also turns it on), and installs a LaunchAgent guard that turns it off when WARP stops serving. IP check shows masked addresses only and reports "hidden" only when the IPs differ and WARP is on. No sudo.

- **Fix: installing the firewall helper from the panel always timed out.** `lab firewall install` ran the pf loader synchronously, but the new loader (daemon mode) waits for Tailscale forever, so the step never returned (panel jobs 95/96, `timeout`, empty output). Install now calls the loader with `--once`; only the LaunchDaemon runs the loop. Regression test + mutant.
- **Overview and Monitoring now show additional disks.** `/api/system` carries the same volume list as `lab sys volumes` (60 s cache, last good result kept if a read fails), and Overview/Monitoring show external/network disks under the main disk so all three views stay in sync.

- **Firewall: block/allow ports from the panel.** New small root helper (`cmd/fwhelper`, LaunchDaemon, Unix socket 0600, caller checked with `LOCAL_PEERCRED`) so the panel itself stays unprivileged. It accepts only `status`, `set <port> tailnet|none|remove` and `confirm`; no shell, fixed loader path, strict JSON, SSH (22) never blockable, critical ports (53/80/443/9100/9101/41641) LAN-block only, max 50 rules, optional auto-revert (`--revert-after`, up to 600 s) unless confirmed. Install once from the panel (Mac login password typed in the card, sent over stdin to the single fixed command `lab firewall install --password-stdin`, never in argv/env, not stored or logged, echoes redacted from job output, step-up required, 5 wrong attempts per 10 min lock the endpoint) or with `lab firewall install` (one sudo prompt); `lab firewall uninstall` / the Remove button detaches the helper and all rules with no sudo (helper op `uninstall`, fixed command list, files removed before the helper stops itself). After install, `lab firewall block|unblock` and the panel need no sudo. New System > Security card "Firewall rules (pf)", per-row "Block from LAN" in the listening-ports table, endpoints `GET /api/firewall`, `POST /api/firewall/rules` (step-up) and `POST /api/firewall/confirm`. "Active" is only shown when the helper proves the rule is in the kernel.
- **Fix: boot loader gave up after ~90 s waiting for Tailscale** and then blocked the port for the tailnet too (those ports then stayed closed to the tailnet until the next reboot). The loader now blocks first, waits for Tailscale indefinitely, re-applies when the Tailscale interface appears/changes or the port list changes, and has `--once`. `lab firewall install` also migrates an older standalone port lock into normal rules.
- **Disks: all mounted volumes.** System > Space and memory only reported `/System/Volumes/Data`, so external disks never appeared. New `lab sys volumes` + `GET /api/sys/volumes` + "Mounted disks" card (internal, external, network; usage, SSD/HDD, near-full status). macOS system volumes are hidden.

- Fix: `lab clean scan` crashed when any app in /Applications or ~/Applications had a malformed `Info.plist` (`ExpatError` is not a `ValueError`), so the disk cleanup scan never refreshed (the panel showed a 9-day-old result). Malformed plists are now skipped.

- **Backup: offsite is now real.** `lab backup dest set --dir /Volumes/<disk>/... [--age-recipient age1...]`; `backup.sh` copies each backup to the external disk, verifies it with `shasum -c`, prunes to the local retention, and records the result in `offsite-last.json`. The panel's "offsite" flag used to be the mere existence of a marker file; it now requires a verified copy younger than 14 days that is still on the mounted disk. A configured but failing offsite raises a panel alert (`backup.offsite`). Backup also dumps Docker app databases (`*-postgres-N` containers) and, when an `age` public key is configured, writes `secrets.tar.gz.age` (site `.env` files, `~/.9router` data, `db.env`, `redis.env`); without a key it is skipped with an explicit log line, never stored in plaintext. `age` 1.4 post-quantum keys (`age1pq1...`, ~2000 chars) are accepted.
- **Fix: "backup is old" alert ignored the schedule.** It used a fixed 36 h threshold, so a weekly schedule would raise it most of the week. The threshold is now N days + 12 h for an N-day schedule.
- **Fix: PHP 8.6 was rejected by `addsite.sh`** (`^8\.[2-5]$`, "harus 8.3, 8.4, atau 8.5") although the UI offered it; `lab worker --php` only knew 8.3-8.5 (hardcoded map). Both now follow the installed series (`PHPS`, `formula()`); the FPM socket decides. New-site and installer forms default to the CLI default PHP (else newest installed) instead of a hardcoded `8.4`; `lab appinstall --php` is optional; the static UI fallback list is gone.
- **Disk:** System > Disk now includes more home folders, such as `~/.colima`. New safe cleanup entry `docker-prune`: dangling images and build cache older than 7 days only (never `-a`, volumes or `system prune`); refuses when Docker is down.
- **Logs:** logrotate now covers 9router, mariadb, colima, regproxy, mailpit and the MySQL error/slow logs. `tailscaled.log` is root-owned and cannot be rotated without sudo.
- **Exposure:** the "service" column used IANA names, misleading for high ports (9100 = `hp-pdl-datastr`); now only for registered ports (<1024).
- **Sessions:** abandoned expired/idle sessions are pruned on every new login (they were only deleted when their own token was reused).
- **Backups table:** row checkbox has a 44x36 hit area (the box stays 22 px).
- **Tests:** `lab db list` output is pinned by a golden file read by both the Python and Go tests.

- Fix: Databases page always showed "no project databases". `lab db list` prints versioned section titles ("MariaDB 11.8:") since the dynamic-version change, but the Go parser only matched the bare "MariaDB:", so every database was dropped. Parser now recognises the engine name with or without a version; regression test uses the real format.

- Fix (found by a real remove/reinstall test): app catalog install ran `compose up` without `--build`, so after switching versions compose reused the old image and the recorded version no longer matched what ran. Install now always builds (cached layers keep it fast when nothing changed). Verified: image id changed after reinstalling v0.9.6, data and .env intact.

- ScopeWeaver catalog default model changed, because the previous one no longer answered.

- Docker page redesign and **app catalog**. Container table: columns reduced to Container (name, image, project), Status (with uptime and CPU/RAM) and Port, with the four actions as labeled buttons in an aligned 2x2 grid; Compose and Image tables use the same fixed-column pattern as the Apps page, and all of them fold into cards on phones. New **Apps** tab: a manifest-driven catalog (`cli/labcli/dockerapps/*.json`), ScopeWeaver as the first entry. Install lets you pick a version (closed list from `git ls-remote`: release tags newest first, then the branch), clones, applies the manifest patches, writes a new 0600 `.env` with a random database password (never overwrites an existing one), runs compose through the existing policy check with retries for flaky networks, creates the tailnet-only nginx site and waits for the app to answer. Remove keeps data, `.env`, volumes and image by default; "also delete all data" needs the app id retyped. New `lab docker app list|versions|install|remove`, API `GET /api/docker/apps`, `GET /api/docker/apps/{id}/versions`, `POST /api/docker/apps/{id}/install|remove` (step-up, validated ids and refs, values from lab re-validated). The 9Router endpoint and model are preconfigured in the app `.env`; the API key is left empty for the owner to fill in.

- Docker (Colima) autostart switch: card "Start automatically" on the Docker page, `lab service autostart docker on|off|status`, `POST /api/services/docker/autostart` (closed id list, step-up required) and an `autostart` field on the services list (docker only, null elsewhere). Fixes a flaw in the old manual mode: starting Colima from the panel left the launchd job enabled, so it came back after a reboot even though autostart was meant to be off. Now `start` re-disables the job after it is loaded when autostart is off (verified on real launchd that `disable` does not stop a running job and that bootstrap is refused while disabled), and `stop` no longer removes autostart when it is on. Default stays off (4 GB VM).

- Fix: radio buttons in the database Change version dialog rendered as huge circles with the label pushed below (only checkboxes had a size rule; radios inherited the full-size input rule). Radios now share the checkbox rule, rows are inline with a 44 px tap target.

- `lab db recover [engine] [--yes]`: diagnosis and recovery for a database version switch that stopped halfway (panel or Mac stopped). It finds a stale lock, a lingering write freeze, a stopped service, config (plist / my.cnf) pointing at a version that never became active, and leftover folders; with `--yes` it restores the active version (config first, then the service, then lifts the freeze, then clears the stale lock). It never deletes data (leftover folders are only reported, an orphaned MySQL plist is moved aside) and refuses while another switch is really running. If the config already points to a new version and the service is answering, it changes nothing and asks for a manual decision because rolling back could lose writes made on the new version. Tested with the real binaries for all three engines (freeze left behind, service stopped while frozen, process killed with a stale lock, healthy instance untouched).

- Databases page: **Change version** for PostgreSQL, MariaDB and MySQL, aaPanel style. A card at the top of the page (visible even with no project database) lists each engine; the dialog shows every available version (Active / Installed / Available / Older, older ones not selectable) and offers **Install and rehearse** (read-only on live data, active version unchanged) or **Install, rehearse and switch** (write freeze, verified copy, service swap, automatic rollback). Both need step-up and retyping the target formula name, and run as a tracked job. New `lab db versions|install|upgrade` and API `GET /api/db/{engine}/versions`, `POST /api/db/{engine}/upgrade`; the panel re-validates everything `lab` returns. The switch button is always enabled (owner decision) and the real service drivers have not been run against live services yet, so take a backup first. If the panel or the Mac is stopped mid-switch the freeze or a stopped service may be left behind.

- `lab db switch <engine> <version> --yes`: major database upgrade with a write freeze, full verification and automatic rollback. Order: prepare the new version on a temporary port (the old one keeps serving), freeze writes on the old one (apps become read-only), copy and verify every table and user, stop the old one, start the new one on the same port, verify again. Any failure restores the old instance and lifts the freeze; old data is never deleted and a failed new data folder is moved aside, not removed. Without `--yes` it only prints the plan. The orchestration (`labcli/dbcut.py`) is tested with the real binaries for PostgreSQL 17 to 18, MySQL 8.4 to 9.7 and MariaDB 11.8 to 12.3 on throwaway instances: freeze really rejects application writes, a full cutover leaves the new version serving on the live port, and both a failed activation and a failed verification restore a writable source. The real service drivers (`labcli/dbcutdrv.py`: brew services for PostgreSQL, launchd for MariaDB and MySQL) are tested with fakes and copies of the real config files but have NOT been run against the live services. After a switch MySQL runs under launchd (`com.macminiops.mysql`) because Homebrew's service forces `var/mysql`; the service catalog and `lab dbcfg` follow `service_kind` in `db-versions.json`.

- `lab db rehearse <engine> <version>`: dry run of a major database upgrade (PostgreSQL 17 to 18, MySQL 8.4 to 9.7, MariaDB 11.8 to 12.3, ...). It reads the live data, restores it into a throwaway instance of the target version on a random loopback port, compares every database, table row count and user, then deletes the instance and the dumps (they contain data and password hashes). Live data is never modified. It refuses downgrades (compared numerically, not as text), a missing target formula, too little disk and databases over 8 GB. The migration engine (`labcli/dbswitch.py`) is tested with the real Homebrew binaries for all three engines (15 integration tests, opt in with `MACPANEL_DB_INTEGRATION=1`) and unit tests. The cutover itself (`lab db switch`) and a panel button are NOT built yet.

- Database versions are no longer hardcoded: a single source (`~/.config/macminiops/db-versions.json`, defaults 17 / 8.4 / 11.8 = what runs today) feeds the CLI (`lab db ...`), the service catalog, `backup.sh`, `logrotate.sh` and the Databases page labels (taken from `/api/services`). New `lab db active [engine] [bin|formula|version]`. The "do not clean" list of database data folders now covers every `postgresql@X` folder found on disk, so an old version kept after a switch stays protected. Groundwork for a later `lab db switch`; behaviour is unchanged today.

- Fix: the Applications page listed a fixed PHP-FPM 8.2-8.5 and tied "8.5" to Homebrew's `php` formula (now 8.6), so 8.6 was missing and 8.5 showed the wrong version and could not be controlled. PHP-FPM rows are now generated from the detected series (`php@X.Y`, `php` only for the newest). Homebrew's alias `php@<latest>` -> `php` is no longer mistaken for a versioned formula, and the active keg is used when old kegs linger.

- New versions are no longer "updates". A new series (PHP 8.7, Node 28, Python 3.15, Go 1.28, ...) appears in a separate **New versions** tab with an Install button and is installed side by side; older versions and the default are untouched. "Update" only moves within the same series. PHP versions are detected dynamically (Homebrew's `php` formula moves to the newest series, so older ones are released to `php@X.Y` by `lab php rotate`); the panel and CLI accept any well-formed `8.N` >= 8.2 instead of a fixed 8.2-8.5 list, and site/task/installer forms list the installed versions. Single-version tools (e.g. Composer) get a Pin/Unpin button (`lab update pin`, `POST /api/updates/pin`) so a new major does not slip in.

- Fix: upgrading a PHP formula (`php@8.x`) left PHP-FPM down and every PHP site returning 502. Homebrew restores its default `www.conf` (a pool on TCP 127.0.0.1:9000) on upgrade, so FPM versions fought over port 9000. `lab update apply` now disables `www.conf`, keeps the existing `dev` pool (tuning preserved), tests the config and only then restarts; a failing config test stops before the restart. Shared with `lab php install` (`prepare_fpm`).
- Updates: `lab update check --json` groups updates by kind (runtime, service, app, tool, library, panel). npm apps such as 9Router are now detected and can be upgraded with a health check and automatic rollback; dependency libraries are upgraded together (`lib:all`, major bumps skipped); a new PHP/Python/Node series counts as major. The panel itself is only reported (upgrade with `make deploy`). The Updates page now has one tab per kind (empty tabs hidden), search and paging per tab, stacked rows on phones, and "All" leaves libraries out (they have their own tab).
- Fix: `make cli-test` swallowed pytest's exit code (a trailing `find` overwrote it), so failing CLI tests did not fail `make check`. It now fails correctly.
- Disk cleanup: rows whose related app is running (e.g. Chrome) are now marked with a lock and "close it first", their checkbox is disabled and "Select all" skips them; a run that cleans nothing says so in a warning instead of "0 B freed". The npm cache is no longer blocked by unrelated Node processes (only `npm`/`pnpm` count), which previously made it impossible to clean while any always-on Node service ran.
- Disk cleanup now detects other apps' caches dynamically: direct subfolders of `~/Library/Caches` and `~/.cache` are scanned on every analysis, so newly installed apps appear without a code change. A new "Detected automatically" card has filters (Safe / Review / Locked / App removed / Apple system), search, paging, a toggle for items under 50 MB, and "select all results". Classes are recomputed at delete time: Apple system caches, running apps and unreadable folders are Locked and never deleted; caches of removed apps are Safe; the rest is Review and needs an explicit confirmation (`--confirm-review`, `review_ack`). Ids are `lc:<name>` / `xc:<name>`, rebuilt server-side from the name, symlinks are never followed.
- PHP versions made explicit: a "Default PHP version" card on PHP and runtime shows the CLI default and the web version per site. The web side is a compact per-version site count (it stays one short row however many sites exist; per-site detail is on the Websites page). The terminal `php` command now follows a shim (`lab php shims`): `.php-version`, then the MacPanel site for the folder (same as the web), then a global default (`lab php default`, also settable from the panel). `php8.2`-`php8.5` always use that version.
- Sizes now match macOS: storage, network and file sizes use base 1000 (GB, as in Finder and System Settings), memory uses base 1024 labelled GB (as in About This Mac). The Disk card also shows the purgeable space macOS can free by itself, so it lines up with the "available" figure in System Settings.
- Extra domains: a pasted full URL is trimmed to the host name when the field loses focus and on save; pressing Enter now adds a new line (it was removed before); a note explains that Public-tab addresses need no registration.
- Sites whose project folder is outside `~/MacPanel/wwwroot` show a clear "not available through the panel" notice on the Deploy and .env tabs instead of a raw load error.
- Temporary public access per site (Public tab, `lab public`) through Cloudflare Quick Tunnel: one loopback listener per site, explicit confirmation + step-up, time limit with automatic shutdown, Activity log, never restarts after reboot. Listener files live in `nginx/public/`, outside `sites/`, so they never appear as sites. Cloudflare Tunnel is an optional app (install/stop/remove from Apps). The Apps page can now install and remove Apache too.
- Extra domains accept any host name (e.g. a Tailscale Funnel name) with an explicit public-exposure confirmation; only `.lab` names get an mkcert certificate.
- **Reinstalling is dependable, and honest about what it cannot do.** `install.sh` now ends with a check of every piece (`lab setup check`) and exits 1 when the panel cannot be used. `--with minimal|recommended` (or a question) adds PHP, one database, Redis, Composer and runtimes through the panel's own commands (`lab setup stack`).
- Fix (`install.sh`): on a clean Mac it stopped when `~/Library/LaunchAgents` did not exist, and it could not create the panel site because the certificate folder did not exist (that error was hidden). It also never installed the backup schedule, log rotation, the PostgreSQL guard link or the firewall helper binary, and never started nginx.
- Fix (`install.sh`): running it again reset the domain to `.lab`, overwrote edited nginx snippets, and dropped the second origin during a domain change. A custom `MACPANEL_HOME` was ignored by nginx and the LaunchAgents. The printed DNS command fed `nameserver 127.0.0.1` to `sudo` as the password. Homebrew's `python3` is now installed because extracting from a backup fails on the Python 3.9 of the Command Line Tools.
- `lab setup db mariadb|mysql|pgsql` installs a database from scratch on loopback with a generated root password. Until now nothing in the repo created `db.env`, although errors told you to run install.sh. Existing data is reused, or refused when its password is unknown.
- Every backup now contains `manifest.json` (packages, pins, runtimes, PHP extensions, services, sites, workers) and `config.tar.gz` (php.ini, pools, my.cnf, dnsmasq, LaunchAgents). Per-project database credentials and proxy connections join the encrypted archive; they were in no backup before.
- Fix: `backup.sh` failed on an installation without all of PostgreSQL and MySQL, or without dotfiles. `lab backup config set` crashed when the schedule was not installed.
- `lab restore plan|packages|db`: compare a backup with this Mac, install missing packages, load a dump into an empty engine. Sites stay a manual, per-site step.
- New guide chapter: Reinstalling MacPanel. New CI workflow `install.yml`, started by hand only, runs the installer on a clean macOS runner (not run yet).
- Fix: on a Mac without every database, `lab db list` and the Databases page failed completely; engines that are not installed are now skipped. System → Disk space failed without Docker or Homebrew.
- Tests: the CLI suite can run on Linux. Tests that need macOS tools carry the `macos` marker; the addsite tests now test this repo's script instead of a copy beside it.

</details>
