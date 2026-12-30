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
