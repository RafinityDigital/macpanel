# Troubleshooting

## `https://panel.lab` does not open
1. Make sure your device is connected to the private network (Tailscale is on).
2. Make sure DNS for the `.lab` domain points to this machine (Split DNS). Check with `dig panel.lab`.
3. Certificate warning: install and trust the local CA (mkcert) on your device. The steps for iPhone and iPad are in the Websites chapter.
4. A **403** response means you are accessing from outside the private network, or your device is not in the list **Devices allowed to open the panel** (Security page).
5. A **502** response means nginx is running but the panel does not answer. In Terminal on the Mac, run `lab setup check`; it names the part that has a problem.

## The panel does not come back up after a rebuild
Reload the LaunchAgent `com.macminiops.panel` with `launchctl bootout` followed by `launchctl bootstrap`, then wait up to 75 seconds. Do not use `kickstart -k`; it force-kills the process.

## A site shows 502
The PHP-FPM service or the proxied app is not running, or its version is not installed. Check the Apps menu and the site's Log tab.

## Cannot log in to Adminer
Choose the right system (MySQL for MariaDB and MySQL, PostgreSQL for Postgres), enter the server `127.0.0.1:<port>`, and use the project credentials from the Databases menu. The ports are MariaDB 3306, MySQL 3307, PostgreSQL 5432.

## A Laravel app does not connect to the database
Match `DB_PORT` in `.env` to the engine: 3306 for MariaDB, 3307 for MySQL. After changing `.env`, run `php artisan config:clear`.

## Forgot password or lost the 2FA device
Use one recovery code when logging in. If you have none, run `~/MacPanel/server/panel/panel user 2fa off <name>` in Terminal on the Mac, log in with your password, then turn 2FA on again in **My profile**. The password can be changed with `~/MacPanel/server/panel/panel user passwd <name>`.

## A new account cannot open the menus
An account with a temporary password can only change its password first. Once it is changed, all menus open. If the temporary password is lost, an admin can reset it from the Users menu.

## The database root password was changed but an app fails to connect
Only clients that use the root account are affected. Update the connection in that client. Projects use their own user and are unchanged.

## Disk full
The System menu, Disk space tab shows the largest folders, including the Docker VM, and what is safe to clean with **Review cleanup**. Old backups are cleaned up from the Backups page. In the disk cleaner, the **Dangling Docker images and old build cache** entry only removes untagged images and build cache older than 7 days (Docker must be running); app images, volumes, and data are not touched.

## Apps lose internet while the proxy is on
Open **System > Proxy**. If it says the internet is on hold, strict mode is holding traffic because the connection does not answer: reconnect, choose another connection, or turn the **Proxy** switch off. If the panel cannot be opened and the **All apps** coverage is on, run this in Terminal on the Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`.

## The Mac is unreachable after a restart
After a restart on an encrypted disk, the full set of services only comes up once someone logs in at the screen. Avoid restarting while away from the machine, unless you are sure the private network connection comes up before login.

## An agent or script gets 401/403 from the API
Check the token with `panelctl whoami`. 401: the token is wrong, expired, or revoked (create a new one in Settings). 403 "this action needs a 'full' level token": the action requires a `full` token. 403 "not available through an API token": that route is intentionally closed to tokens.
