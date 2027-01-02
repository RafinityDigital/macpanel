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
