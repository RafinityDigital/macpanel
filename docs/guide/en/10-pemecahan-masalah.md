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
