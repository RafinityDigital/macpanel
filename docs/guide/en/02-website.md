# Websites

Every site is served by nginx and reachable at `https://<name>.lab` with a local certificate. Its files are in `wwwroot/<name>`.

## Adding a site
Open the **Websites** menu, then **Add site**. Choose a type:
- **PHP**: Laravel, WordPress, or plain PHP; choose the PHP version.
- **Static**: HTML, CSS, JS.
- **Proxy**: forwards to a local app (Node, Go, Python, container) on a given port.

Site names may contain only lowercase letters, digits, and hyphens. System names (for example `panel`, `db`) cannot be used.

For sites that need `.htaccess`, tick **Serve with Apache** (Apache must already be installed and running in the Apps menu).

## Quick install
The **Quick install** button creates a complete Laravel or WordPress project: folder, new database, `.env` or `wp-config.php` file, and the site. You can choose MariaDB or MySQL. If it fails midway, everything newly created is cleaned up automatically.

## Go, Python, and Next.js projects
In **Quick install**, choose **Go**, **Python**, or **Next.js**. The panel creates:
1. A project folder containing a working app skeleton (Go: `net/http`; Python: a `.venv` virtualenv and `app.py`; Next.js: `create-next-app` with TypeScript, App Router, and pnpm).
2. A **worker** (a background process under launchd) that runs the app on `127.0.0.1` at an automatically chosen port (3100-3999) or a port you specify, and comes back if it dies or after a restart.
3. A proxy site `https://<name>.lab` that forwards to that port.

The runtime version (Go, Python, Node) can be chosen; leaving it empty means the default version from the **Runtimes** menu. The app listens only on `127.0.0.1`; the only way in is nginx. If any step fails (for example the build, or the app does not respond), the newly created folder, worker, and site are cleaned up automatically.

The **Deploy** tab recognizes these projects: Go runs `go build`, Python runs `pip install -r requirements.txt`, Next.js installs and builds with pnpm or npm, and then **Restart the app (worker)** restarts its worker. Deleting the site also stops and deletes its worker. App logs are in the **Workers and cron** menu.

For an existing project, use **Add site** with the Proxy type and create its worker yourself in **Workers and cron**.

## Local domain (site suffix)

Every site uses one global suffix, `.lab` by default. It is set under **Settings, Local domain** and is the reference for nginx, certificates, local DNS, the panel and this guide (wherever `.lab` is written, read it as your suffix).

To change it, press **Change suffix** and follow three steps:

1. **Choose.** Pick a suggestion (`.lab`, `.test`, `.internal`, `.home.arpa`) or type your own. The panel rates it instantly: *Recommended*, *Careful* (needs an agreement checkbox) or *Rejected*. A suffix is rejected when the system reserves it (`.local` clashes with mDNS, `.localhost` only works on this machine) or when it is a real internet suffix or one browsers force to HTTPS (`.dev`, `.app`, `.com`, country codes).
2. **Review.** A table shows each site's new name, what is rewritten, the `.env` files and Docker apps you need to adjust, and the split DNS values for Tailscale.
3. **Confirm.** Retype the new suffix and enter your sudo password (used once for dnsmasq and `/etc/resolver`, not stored).

What happens: the old configuration is backed up, certificates are reissued, nginx and dnsmasq are rewritten, and the panel restarts briefly. During the **transition** the old and new names are served side by side so devices that are not ready are not locked out. If anything fails midway, every file is restored automatically.

Once you are signed in at the new address and every device uses the new suffix, press **Finish** to switch the old name off. While the transition is unfinished, **Roll back** restores the whole configuration from the backup.

Not changed automatically, and reported at the end:

- **Tailscale DNS** for laptops and phones: add split DNS in the Tailscale admin console with the values shown.
- **Project `.env` files** (e.g. `APP_URL`): the panel only names the file and key, and never reads or shows the values.
- **Docker apps** that store the domain name: the name in the compose file is replaced, but the app needs a restart.

Login sessions do not carry across domains, so sign in again at the new address.

## Opening sites from an iPhone or iPad
Site certificates are issued by a local CA (mkcert) on the Mac, so other devices show a warning until they trust that CA. You do this once per device:

1. Connect the device to the private network (Tailscale) and make sure Split DNS for `.lab` is set up.
2. In Terminal on the Mac, run `mkcert -CAROOT` to see the folder, then send the file `rootCA.pem` to the device, for example with AirDrop.
3. On the iPhone or iPad, open the file, then install it under **Settings > General > VPN & Device Management**.
4. Turn on trust under **Settings > General > About > Certificate Trust Settings**. Without this step the warning stays.

Never share `rootCA-key.pem` from the same folder. Anyone who has it can create fake certificates that all your devices trust. Install the certificate only on devices you own.

## Per-site settings
Click a site name to open its tabs:
| Tab | Purpose |
|---|---|
| General | PHP version, folder or port, routing preset (Laravel, WordPress, static, SPA), upload limit, read timeout, force HTTPS, gzip |
| Domain | Additional domains, up to 10. `name.lab` names get a local certificate. Any other name (e.g. a Tailscale Funnel name) is accepted without a certificate and needs your confirmation that the site may become public, because the tailnet restriction does not stop Funnel traffic |
| Access | Basic auth users and IP limits |
| .env | View and edit the `.env` file (requires re-verification; the last 3 backups are kept) |
| Traffic | Access log summary: requests, data sent, top pages and IPs |
| Deploy | Pull code from git, composer, npm/pnpm, migrations; also the GitHub webhook |
| Rewrite | Rewrite and redirect rules |
| SSL | Certificate expiry and the **Reissue certificate** button |
| Public | Temporary public access (see below) |
| nginx config | Configuration editor with version history and a test before applying |
| Log | Access and error logs |

System sites have no Deploy and Public tabs. The **Clone** button is at the top of the site page; the pause button is in the site list.

A configuration that fails `nginx -t` is not applied.

## Pausing and deleting
- **Pause** disables the site without deleting its files.
- **Delete** removes the configuration and certificate; the project folder is not deleted. You must retype the site name.
- System sites cannot be paused or deleted.

## Temporary public access (Public tab)
To test with people outside the private network, the **Public** tab opens a single site to the internet through a Cloudflare Quick Tunnel (no account and no domain). Install **Cloudflare Tunnel** first from the Apps page.
- Tick the confirmation, choose a time limit (30 minutes to 24 hours), then **Open to the public**. A random `https://…trycloudflare.com` address appears; copy and share it.
- Each site has its own local listener, so only that site is exposed. System sites and proxies to internal services are refused. Hidden files (`.env`, `.git`) are always refused.
- There is no extra login, the address changes every time it is turned on, and there is no availability guarantee. Use test data.
- It turns off automatically when the time runs out, or press **Turn off now**. It does not come back on after a reboot. Apache sites are not supported yet.
- The number of sites that can be public at the same time is not limited (one `cloudflared` process each).

## Deploy webhook (GitHub)
In the Deploy tab, enable the webhook and choose the branch and the deploy steps that are allowed. The panel shows the secret once; save it in the GitHub webhook settings. Every request's signature is verified, and invalid requests are answered with 404. The webhook receiver listens only on loopback; exposing it to the internet (for example through a tunnel) is your decision and is not done automatically. A push that arrives while a deploy is running is deployed once afterwards.
