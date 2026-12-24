# Backups

## What a backup contains
Every backup contains: the files of all sites (`wwwroot`), a dump of every database (MariaDB, MySQL, PostgreSQL), personal configuration files (dotfiles), SSH public keys, and a snapshot of the panel database, plus a `SHA256SUMS` checklist for verifying integrity. If Docker is running, the database dump from the PostgreSQL containers of Docker apps (names ending in `-postgres-N`) is saved as well; if Docker is off, that part is skipped and noted in the log. It also contains `manifest.json` (Homebrew packages, runtimes, PHP extensions, services, sites, workers) and `config.tar.gz` (php.ini, PHP pools, my.cnf, dnsmasq, LaunchAgents). Configuration files that appear to hold secrets are left out and named in the manifest. Database engines that are not installed are skipped. SSH private keys, the TOTP encryption key and the certificate CA are deliberately not included. Docker volumes are not included either. Restoring is described in the chapter Reinstalling MacPanel. Archives are stored in the `backup/` folder.

## Encrypted secrets (optional, strongly recommended)
Site `.env` files, 9Router data, `db.env`, `redis.env`, per-project database credentials and proxy connections are **not** included in plain text. If you provide an `age` **public key**, they are all wrapped in a single `secrets.tar.gz.age` file that only the holder of the private key can open:

1. On a device you trust (not the Mac): `age-keygen -o age-key.txt`. Keep that file somewhere safe outside this Mac. Do not send its contents to anyone, including in chat.
2. Take the `Public key: age1...` line (the public key is safe to share), then: `lab backup dest set --age-recipient age1...`.
3. To restore: `age -d -i age-key.txt secrets.tar.gz.age | tar -xzf - -C ~`.
4. Optional: also keep a copy of the private key in the Mac Keychain for quick restores, then read it with `security find-generic-password -s service-name -w | age -d -i - secrets.tar.gz.age | tar -xzf - -C ~`. The Keychain copy does not replace the offline copy: if the Mac dies, the Keychain goes with it.

Without a public key, this step is skipped with a clear message in the log; no secrets are stored in plain text.

## Backup location (one location, selectable)
Backups are written to **one location** at a time. In the **Backup location** card (Backup page) you choose between the internal disk and any external disk that is plugged in. The list is read from the system (not a fixed list) with each disk's format and free space, so a new disk shows up by itself.

- **The internal disk is not a real backup**: if the Mac fails or is lost, the backups go with it. The panel warns you when you pick it. Choose an external disk when you have one.
- **exFAT, FAT, and NTFS have no file permissions.** Backups contain database dumps, so anyone who plugs that disk into another computer can read them. The panel warns about these formats. APFS (preferably encrypted) is safer.
- An external disk keeps backups in `macmini-backup/<date-time>/`. The panel assembles a backup on the internal disk, copies it to the disk, **verifies the checksum**, and only then counts it as done.
- **The disk name is not the marker.** The `macmini-backup` folder is created when you choose the disk, and backups are only written if that folder is there. Another disk that happens to have the same name is never written to. If the disk was reformatted, choose the location again (the internal disk first, then that disk).
- **Disk unplugged**: its rows stay in the list labelled *Not found*, with Browse and select disabled. The overview shows a backup-location-not-found warning. If a scheduled backup is due while the disk is missing, it is **skipped with a warning** (not a silent failure) and runs by itself once the disk is plugged in, only if one is actually due. A manual `lab backup run` fails with a clear message.
- **Changing the location** does not move old backups: they stay where they are and stay in the list with their location. Select backups and use **Move to the location in use** to bring them over: each backup is copied, its checksum is verified, and only then the original is deleted (failed verification = the original stays).
- Retention (count and age) only applies to the location in use. Backups at an old location are not pruned automatically; delete them by hand if needed.
- Choosing a location **turns off the old offsite copy** (below): there is now one location.
- From the terminal: `lab backup loc list` (JSON), `lab backup loc set --loc internal` or `--loc "/Volumes/<disk>"`, `lab backup loc move --names <date-time> ...`. For an old disk you no longer use, the **Remove from list** button (or `lab backup loc forget --loc "/Volumes/<disk>"`) drops it from the list without touching the disk; only for a disk that is unplugged and not the location in use.

## Old offsite copy (external disk)
This section applies if you have not chosen a location in the **Backup location** card. Choosing a location turns this offsite copy off. A copy on the same disk is not a real backup. Set a destination on an external disk:

- `lab backup dest set --dir "/Volumes/<disk name>/<folder>"` (the folder must already exist and be writable).
- Each backup is then copied to `macmini-backup/<date-time>/` on that disk, **verified with a checksum**, and the number of copies follows the local retention. `lab backup dest status` shows the latest result.
- The panel only declares the offsite copy safe if the latest copy passed verification, is less than 14 days old, and is still on the disk. If the disk is not plugged in or the copy fails, a **warning** appears in the panel rather than failing silently.

## Schedule and retention
- Automatic backups are run by launchd. On the **Backups** page you can set the time, the **interval (1 to 30 days)**, the retention, and **turn automatic backup off** entirely if the disk feels full. While it is off, no new copies are made until it is turned on again or "Run now" is clicked; manual backups still work. A backup missed because the Mac was off is made up once, about five minutes after login. Every installed database must be included: if one of the engines is off, that whole backup is cancelled and the message names the engine.
- From the terminal: `lab backup config set --time 02:30 --keep 7 --every-days 2` (interval) and `--enabled no` (turn off). `lab backup run` always runs a backup even if the schedule is off.
- Retention is by number of archives (`KEEP`) and age (`DAYS`). The newest archive is never deleted.
- The "last backup is old" warning follows the schedule: daily is 36 hours, every N days is N days plus 12 hours.

## The Backups page
- View the list of archives and their sizes.
- **Browse** the contents of an archive and extract files or folders to `backup/restore/`; the original files are not overwritten. The top of the window says **which disk** the archive is on, its **full path** (with a copy button), its size, and its file count. Each row shows a size and a modified date (a folder's size is the total of everything inside), the breadcrumb above the list is clickable to go up, and long lists are split into pages with a search box. The first read of a large archive takes a few seconds (its contents are indexed); after that every folder opens instantly.
  - Extracted files are on the **Mac mini**, not on the computer you use to open the panel. The path is shown when it finishes.
  - Names with parentheses, square brackets, or `%` (for example a `(main)` or `[id]` folder) can be opened and extracted. Names containing a semicolon, dollar sign, backtick, pipe, angle bracket, backslash, double quote, asterisk, or question mark are listed but cannot be extracted, and the row says why.
  - `._name` files (macOS metadata) are hidden from the list; they are still included when their parent folder is extracted.
- **Clean up**: delete by selection or automatically according to retention, with a preview before it runs. Only files matching the dump or extraction pattern are deleted.
- **Restore from backup**: for moving to a new Mac. Brings back the sites, databases, workers and cron jobs you tick in one go; nothing that already exists is overwritten. A disk that is not connected is named. **Check backup** only reads, so you can use it to test your backups. The steps are in the chapter Reinstalling MacPanel.

## Important
When the backup location is the internal disk, backups are stored on the same disk as the data. That protects against accidental deletion, but **not** against disk failure or loss of the device. Choose an external disk in the **Backup location** card, and test your backups regularly (**Restore from backup**, the **Check backup** button).
