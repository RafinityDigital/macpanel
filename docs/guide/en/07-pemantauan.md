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
