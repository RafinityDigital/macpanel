# Reinstalling MacPanel

This chapter covers three situations: a new Mac, the same Mac after `macpanel uninstall`, and a new Mac with an old backup. Reinstalling is **not** fully automatic: the panel is, its contents and secrets are not. The table shows where the line is.

MacPanel only works on a Mac with Apple Silicon (M1 or newer). Have a phone with an authenticator app ready: the installer offers to create the admin account (password of at least 12 characters), then shows a QR code for 2FA and 10 recovery codes once. Its second question offers PHP, a database, Redis and the runtimes. If you answer `N`, the panel works, but you cannot create PHP sites and databases until you run `macpanel setup stack`.

| Part | Installed by `install.sh` | With one command | By you | In the backup |
|---|---|---|---|---|
| Panel, nginx, certificates, `macpanel` | yes | | | code and nginx files |
| Backup schedule, log rotation | yes | `macpanel setup agents` | | schedule |
| PHP, Redis, Composer, Node, Python, Go | only with `--with recommended` | `macpanel setup stack` | | package list, php.ini, pools |
| MariaDB, MySQL, PostgreSQL | one, with `--with recommended` | `macpanel setup db <engine>` | | dumps of every database |
| Other Homebrew packages | | `macpanel restore packages` | from third-party taps | package list |
| Sites | | **Restore from backup** in the panel | | files (without `node_modules`, `dist`, `.env`) |
| Database passwords, `.env` | | restored together with your `age` key | keep the key safe | only if an `age` public key is set |
| Git deploy key | | | create it again on the site's **Deploy** tab, then paste it into the repository | no |
| VPN accounts in the Proxy tab | | | paste again, or open with the `age` key | only when an `age` public key is set |
| Cloudflare WARP, All apps | | | from the Proxy tab, see "Proxy tab" below | no |
| Workers and cron jobs | | **Restore from backup**, or `macpanel setup workers` after uninstall level 2 | turn on after checking | definitions and scripts |
| Panel accounts | | | create new, or new 2FA | `panel.db`, without the 2FA key |
| `.lab` DNS, certificate trust | files are prepared | | the printed `sudo` commands | |
| Tailscale | | `macpanel tailscale install` | log in | no |
| Docker | | `macpanel app install docker` | | PostgreSQL dumps only, **not volumes** |
| Adminer, Uptime Kuma, the local DNS resolver on port 5354 | | | install by hand | files and LaunchAgents |

## New Mac
1. Open Terminal and paste the line below this list. It checks the Mac, downloads MacPanel to `~/MacPanel/server/panel`, and starts the installer. The panel itself comes finished from the release page, so Go, Node and pnpm are not needed.
2. If Homebrew is missing, you are asked whether to install it. Answer `y`: its official installer asks for your Mac password itself and also installs the Command Line Tools. Then run the "Next steps" commands it prints, so that Terminal finds `brew` and `macpanel`.
3. The installer shows its plan. Nothing is installed before you answer `y`.
4. Answer `y` to the second question if you also want PHP, MariaDB, Redis and the runtimes. Without questions: add ` -- --yes --with recommended --php 8.4 --db pgsql` to the end of the line. Homebrew is still asked about.
5. The installer ends with a check. `OK` is done, `TODO` is for you (the command is printed below it), `FAIL` means the panel cannot be used yet. Run `./install.sh` again at any time; what exists is skipped and your changes are not overwritten.
6. The TODO lines also show in the panel: on the **Start here** card of the **Overview**, and in full in **Settings**, on the **Installation health** card. After doing them, check again there or with `macpanel setup check --lang en`.

The line for step 1:
```
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"
```
If the download stops halfway, paste the same line again. When MacPanel is already installed it changes nothing and points to the Updates page.

### By hand, or built on this Mac
With Homebrew and the Command Line Tools (`xcode-select --install`) in place, you can do the same steps yourself:
```
git clone -b stable https://github.com/RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run
./install.sh
```
`./install.sh --build` builds the panel on this Mac instead of downloading it, and installs Go, Node and pnpm with Homebrew when they are missing. Code that is not exactly a release is always built.

- **"could not be downloaded"**: nothing was changed. Check the internet connection and try again in a few minutes.
- **"was refused"**: the downloaded package did not pass its checks. It is not used and nothing was changed. Please report it.

## Updating MacPanel
The **Updates** page tells you when there is a new version and installs it with the **Update MacPanel** button. From version 0.3.1 or older, or when the panel cannot be opened, install it from Terminal:
```
cd ~/MacPanel/server/panel
git pull --ff-only
./install.sh --yes
```
Sites, databases, accounts and configuration files you changed are left alone. The panel restarts at the end. `CHANGELOG.md` lists what each version changes.

## Same Mac after an uninstall
**Level 1** (panel only): run `./install.sh` from `~/MacPanel/server/panel`. Sites, databases and accounts are still there. The uninstall deleted the 2FA key from the Keychain, so old codes no longer work: run `~/MacPanel/server/panel/panel user 2fa on <name>` for a new key. Turn proxy connections, encrypted DNS and the firewall helper on again from the panel. If backups go to an external disk, choose the location again so that backups also run when the disk is connected.

**Level 2** (apps stopped): the same, then start what you need. The data is still there and is reused, not recreated.
```
macpanel setup db mariadb            # likewise mysql, pgsql
macpanel service start php-8.4       # likewise redis, mailpit
macpanel app install docker          # only puts its LaunchAgent back
macpanel setup workers               # workers and cron jobs saved by the uninstall
```
This level removes port blocks: add them again under **System > Firewall & ports**. Uptime Kuma without Docker and Adminer have no installer in the panel; the Uptime Kuma LaunchAgent is in `config.tar.gz` in the backup.

**Level 3** (everything removed): treat it as a new Mac with a backup. The final backup is in the `macpanel-final-...` folder you chose during the uninstall.

## Proxy tab
The code comes with the panel, but the proxy does **not** turn on by itself: installing a network app and an administrator service needs your password and approval. Do this once in **System > Proxy**:
1. **Cloudflare WARP:** **Add connection**, choose Cloudflare WARP, enter the Mac password. Approve the network extension if macOS asks, then press **Connect WARP**. A new Mac gets a new WARP registration.
2. **VPN accounts** (Trojan, VLESS, and others): **Add connection**, then paste the link or subscription URL. After uninstall levels 1 and 2 the list is still there; just press **Start**.
3. **All apps:** choose the connection, choose **All apps**, enter the Mac password, press **Set up**, then turn on the **Proxy** switch.
4. **Strict mode** and **encrypted DNS** start turned off on a new Mac. Turn them on if you need them.

The panel takes care of excluding the Tailscale servers, testing UDP, and returning WARP to Proxy mode; there is nothing to configure. On a macOS version this MacPanel release does not know yet, **Set up** is refused with the reason: update MacPanel first.

## New Mac with an old backup
The panel brings back sites, databases, workers and cron jobs. You prepare the panel itself, the database engines and the PHP versions the old sites use.
1. Want to keep the old panel accounts and history? Before installing, create the folder `~/.config/macminiops/panel` and copy `panel.db` from the backup into it. Otherwise skip this; a new account is created at the end of the installation.
2. Install as on a new Mac, with the common stack: `./install.sh --yes --with recommended`. If you use the old `panel.db`, create a new 2FA key: `~/MacPanel/server/panel/panel user 2fa on <name>`.
3. Connect the backup disk and install `age`, which opens the `.env` files: `brew install age`. Have the `age` private key ready that you keep outside the old Mac.
4. Open **Backups**, then **Restore from backup**. Choose the backup, paste the key, press **Check backup**. The panel first verifies every file; a damaged or incomplete backup is refused with the reason.
5. Tick the sites, databases, workers and cron jobs you want. Items that cannot be selected yet say why, for example PHP 8.2 is not installed, with a link to the page that installs it. If the backup does not record which site a database belongs to, the panel asks.
6. Press **Show the plan**, read it, then **Restore**. Results are shown per site: succeeded, needs action, or failed at which step and what to do. One failing site does not stop the others. Running it again skips what is finished.
7. Open each site and check it. Then turn on workers and cron jobs one by one under **Workers and cron**, with **Turn on**. They are all restored turned off, so queues and emails do not start by themselves.
8. Tailscale: `macpanel tailscale install --apply`, `tailscale up`, then open **System > DNS**. The IP is new, so DNS for your other devices has to be updated.
9. Trust the new certificates on every device; the old CA is deliberately not in the backup.
10. Finally choose the backup location. Backups of the old Mac in the same folder count towards retention, so move them first if you want to keep them.

### What the panel does while restoring
- **Nothing is overwritten.** Folders, addresses, databases, workers and cron jobs that already exist on this Mac are skipped, also when you run it again. A site or database that is already here is only replaced when you tick it yourself, and the current version is kept first; see "Taking one site or database back" in the chapter Backups.
- **A partial backup** can still be used. Databases that are not in it are named, along with the last backup that has them.
- **The key** is used only during the restore. It is not stored and does not appear in logs or the job history. Without a key, sites are still restored but without `.env`, and marked as such.
- **Databases** are created with their own user, with the old password if it was saved. Otherwise a new password is generated and `.env` is updated; the result says so. Schedules inside a database (EVENT) are turned off too.
- **Packages and build** (Composer, npm, pnpm, uv, pip) run project code as your user. You can turn this step off. Database migrations are never run.
- **A different home folder or domain suffix** is adjusted in `.env`, nginx, workers and cron jobs. The result names the variables that changed.
- **Addresses** use the old nginx settings if they are still valid. If not, the address is registered with standard settings and the result says so. A password-protected site is never registered without its password.

### From the Terminal
```
macpanel restore list                             # backups on every connected disk
macpanel restore check <folder> --key-stdin < age-key.txt
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin < age-key.txt         # plan only
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin --yes < age-key.txt
```

### Still manual
- Other Homebrew packages: `macpanel restore plan <folder>` compares, `macpanel restore packages <folder> --yes` installs their current versions. Mac apps are included only with `--casks`.
- php.ini, my.cnf and other LaunchAgents are in `config.tar.gz`. Unpack it into a separate folder, compare, then copy what you need: `mkdir ~/old && tar -xzf config.tar.gz -C ~/old`.
- Extra folders are in `folders.tar.gz`. Get them with **Browse** on the Backups page, or `tar -xzf folders.tar.gz -C ~/old`.
- Proxy connections are in the encrypted archive. Docker volumes are not in the backup.
- Backups made by an older MacPanel have no workers, cron jobs or package list. The restore page says what is missing; the rest can still be restored.

## Test your backup before you need it
The **Restore test** (chapter Backups) restores a backup into a temporary place at regular intervals. Also run **Check backup** now and then while the old Mac still works, so gaps in the backup show up before you need it. Restoring onto another Mac and restoring sites served by Apache have not been tested on a real machine yet. Keep the old Mac and its backup until you have checked every site and database.
