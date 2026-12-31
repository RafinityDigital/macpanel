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
