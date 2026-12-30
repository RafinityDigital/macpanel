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
