# Reinstalling MacPanel

This chapter covers three situations: a new Mac, the same Mac after `lab uninstall`, and a new Mac with an old backup. Reinstalling is **not** fully automatic: the panel is, its contents and secrets are not. The table shows where the line is.

| Part | Installed by `install.sh` | With one command | By you | In the backup |
|---|---|---|---|---|
| Panel, nginx, certificates, `lab` | yes | | | code and nginx files |
| Backup schedule, log rotation | yes | `lab setup agents` | | schedule |
| PHP, Redis, Composer, Node, Python, Go | only with `--with recommended` | `lab setup stack` | | package list, php.ini, pools |
| MariaDB, MySQL, PostgreSQL | one, with `--with recommended` | `lab setup db <engine>` | | dumps of every database |
| Other Homebrew packages | | `lab restore packages` | from third-party taps | package list |
| Sites | | | one at a time | files (without `node_modules`, `dist`, `.env`) |
| Database passwords, `.env`, proxy connections | | | open with your `age` key | only if an `age` public key is set |
| Workers and cron jobs | | `lab setup workers` (after uninstall level 2) | from the backup | definitions and scripts |
| Panel accounts | | | create new, or new 2FA | `panel.db`, without the 2FA key |
| `.lab` DNS, certificate trust | files are prepared | | the printed `sudo` commands | |
| Tailscale | | `lab tailscale install` | log in | no |
| Docker | | `lab app install docker` | | PostgreSQL dumps only, **not volumes** |
| Adminer, Uptime Kuma, the local DNS resolver on port 5354 | | | install by hand | files and LaunchAgents |

## New Mac
1. Install the Command Line Tools: `xcode-select --install`, and wait until it finishes.
2. Install Homebrew from `https://brew.sh`, then run the two "Next steps" commands it prints so that Terminal finds `brew`.
3. Sign in to GitHub, then get the installer and run it. The MacPanel repo is private: without signing in to an account that has access, GitHub answers "not found". In `gh auth login` choose GitHub.com, HTTPS, and sign in with the browser. Keep your GitHub password and 2FA somewhere other than the old Mac.
```
brew install gh
gh auth login
gh repo clone RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run
./install.sh
```
4. Answer `y` to the second question if you also want PHP, MariaDB, Redis and the runtimes. Without questions: `./install.sh --yes --with recommended --php 8.4 --db pgsql`.
5. The installer ends with a check. `OK` is done, `TODO` is for you (the command is printed below it), `FAIL` means the panel cannot be used yet. Run `./install.sh` again at any time; what exists is skipped and your changes are not overwritten.
6. After doing the TODO lines, check again with `lab setup check`.

## Same Mac after an uninstall
**Level 1** (panel only): run `./install.sh` from `~/MacPanel/server/panel`. Sites, databases and accounts are still there. The uninstall deleted the 2FA key from the Keychain, so old codes no longer work: run `~/MacPanel/server/panel/panel user 2fa on <name>` for a new key. Turn proxy connections, encrypted DNS and the firewall helper on again from the panel. If backups go to an external disk, choose the location again so that backups also run when the disk is connected.

**Level 2** (apps stopped): the same, then start what you need. The data is still there and is reused, not recreated.
```
lab setup db mariadb            # likewise mysql, pgsql
lab service start php-8.4       # likewise redis, mailpit
lab app install docker          # only puts its LaunchAgent back
lab setup workers               # workers and cron jobs saved by the uninstall
```
This level removes port blocks: add them again under System, Firewall and ports. Uptime Kuma and Adminer have no installer in the panel; the Uptime Kuma LaunchAgent is in `config.tar.gz` in the backup.

**Level 3** (everything removed): treat it as a new Mac with a backup. The final backup is in the `macpanel-final-...` folder you chose during the uninstall.

## New Mac with an old backup
The order matters: secrets first, so the new databases use the old passwords. The example uses a disk named `Disk`; set `B` to your newest backup folder.
1. Want to keep the old panel accounts and history? Before installing, create the folder `~/.config/macminiops/panel` and copy `panel.db` from the backup into it. Otherwise skip this; a new account is created at the end of the installation.
2. Install as on a new Mac, without the stack: `./install.sh --yes`. If you use the old `panel.db`, create a new 2FA key: `~/MacPanel/server/panel/panel user 2fa on <name>`.
3. See what would be restored. This only reads:
```
lab restore plan /Volumes/Disk/macmini-backup
B=/Volumes/Disk/macmini-backup/20260101-023000
```
4. Open the secrets with the `age` private key you keep outside the old Mac. Without that key, or if the plan says there are no secrets, passwords and `.env` files must be recreated.
```
brew install age
age -d -i kunci-age.txt "$B/secrets.tar.gz.age" | tar -xzf - -k -C ~
```
5. Install the missing packages. You get current versions, not the old ones. Mac apps are included only with `--casks`.
```
lab restore packages "$B"
lab restore packages "$B" --yes
```
6. Restore databases one at a time. A dump is refused if the engine already contains databases. PostgreSQL role passwords are not in the dump: run `lab db passwd <name> --engine pgsql` per project, then update its `.env`.
```
lab setup db mariadb
lab restore db mariadb "$B" --yes
```
7. Restore sites one at a time. `-k` does not overwrite files that already exist. `node_modules`, `.venv`, `.next` and `dist` are not in the backup: install the project's packages and build it again.
```
tar -xzf "$B/developer.tar.gz" -k -C ~ MacPanel/wwwroot/shop
lab site add shop ~/MacPanel/wwwroot/shop/public --php 8.4
```
8. Workers, cron jobs and settings (php.ini, my.cnf) are in `config.tar.gz`. Unpack it into a separate folder, compare, then copy what you need: `mkdir ~/old && tar -xzf "$B/config.tar.gz" -C ~/old`. Recreating workers and cron jobs in the panel is the safest way.
9. Tailscale: `lab tailscale install --apply`, `tailscale up`, then System, DNS. The IP is new, so DNS for your other devices has to be updated.
10. Trust the new certificates on every device; the old CA is deliberately not in the backup.
11. Finally choose the backup location. Backups of the old Mac in the same folder count towards retention, so move them first if you want to keep them.

## What is not proven yet
The installer is tested automatically with stand-ins for Homebrew, launchd, the Keychain and nginx, and loading dumps is tested with real databases. A real installation from scratch is only proven on a clean Mac or by the `install` job in GitHub Actions. Run `lab restore plan` now and then while the old Mac still works, so gaps in the backup show up before you need it.
