# Docker

Docker is optional and uses no resources until it is installed and started. The panel uses **Colima**: a lightweight virtual machine with no GUI app, running in the background through launchd.

## Installing and starting
1. Open the **Apps** menu, find **Docker (Colima)**, then **Install**. The panel installs Colima, the Docker CLI, and the Compose plugin through Homebrew (requires internet).
2. Click **Start**. The first start downloads the VM image and can take a few minutes.
3. The **Docker** menu opens with the tabs Apps (catalog), Containers, Compose projects, and Images.

The virtual machine is limited to 2 CPUs, 4 GB RAM, and 40 GB disk. From your computer, **only the wwwroot folder** is shared with the VM, not your whole home folder. Uninstalling Docker deletes the VM. Containers, images, and volumes are kept and used again if Docker is reinstalled; the result names their folder in case you want to delete it yourself.

## Containers
The **Containers** tab shows the name, image, status and uptime, ports, and CPU and RAM usage. You can start, stop, restart, view logs, and delete containers. Deleting requires re-verification and retyping the name. Data in volumes is not deleted when a container is deleted.

## Compose projects
Put `compose.yaml` (or `docker-compose.yml`) in a site folder, for example `wwwroot/<name>`. The **Compose projects** tab lists it; **Start** runs `docker compose up -d`, **Stop** runs `down`.

To stay safe, the file is checked before it is run. Only options the panel knows are accepted; among those **rejected** are:
- `privileged` (also in `post_start` and `pre_stop`), `cap_add`, `devices`, `sysctls`, `provider`, and `use_api_socket`;
- `network_mode`, `pid`, or `ipc` that use the host or another container (`service:<name>` in the same file is fine);
- `security_opt` other than `no-new-privileges`;
- mounts, `env_file`, `secrets`, `configs`, and build folders outside wwwroot, or ones that include `docker.sock`;
- ports that are not bound to `127.0.0.1`. Write `"127.0.0.1:8080:80"`, not `"8080:80"` or `"80"`.

To open a container app over HTTPS, create a **Proxy** site to that port in the Websites menu.

## Images
The **Images** tab: pull images (lowercase name, tags may use capitals, e.g. `nginx:1.27`), delete images, and clear images without a name (build leftovers) with **Clean build leftovers**.

## Docker data location

The **Docker data location** card shows which disk holds images, containers, and volumes (the Colima VM data disk) and can move it to **Internal** or to an external disk that is mounted now. The VM boot disk and Colima config stay on the internal disk; Homebrew programs and native databases are never moved.

- Targets come from the disks mounted now. Disks that are not APFS (for example exFAT), read only, or short on space are listed but cannot be chosen, with the reason.
- **Move** (type `move`) runs in the background: Docker is stopped, the data is copied and compared byte by byte, Docker is pointed at the new location, started again, and the containers that were running are checked. If Docker fails to start, the panel switches back to the old location.
- The old location is **not deleted**; it shows up as a backup. Remove it with **Delete backup** (type `delete`) once Docker works. While a backup exists, the next move is refused.
- Data on an external disk: the disk must be connected before Docker starts and must not be unplugged while Docker runs. If that disk is not mounted, **Start Docker** (and `macpanel service start|restart docker`) refuses with a message naming the disk; autostart at login waits and retries every 30 seconds until the disk is mounted. The first time, macOS shows a *Removable Volumes* permission dialog for colima on the Mac's screen; click Allow (or System Settings > Privacy & Security > Files & Folders). Without it Docker stalls while reading the disk, with no error message.
- From Terminal: `macpanel docker location status|move <internal|/Volumes/name>|forget-backup`.

## Stopping Docker

On the Docker page, **Stop Docker** sits in the status row (right of the version and container chips). Its dialog lists the running containers that will stop. Start and stop run as background jobs (booting the VM can take 1 to 5 minutes), so they are not cut off by the request time limit; progress shows under **Jobs** in the top bar.

When you press **Stop** or **Restart** on Docker in the Apps page, the dialog lists what stops with it: how many containers are running, which Compose projects or standalone containers they belong to, and the nginx sites that depend on them. The list is paged (5 rows) so the dialog does not grow tall. It is read-only, so if it cannot be read you can still continue with the stop.

Once Docker is stopped, sites running inside it answer with an error (502) until Docker is started again. The panel recognizes them through the loopback ports in the project's compose file and raises a **"<site> is waiting for Docker"** warning (not a site failure) linking to the Docker page. A site that fails while Docker is running still raises an important alert. Containers with an automatic restart policy (`unless-stopped`) come back on their own when Docker starts.

## What is deliberately missing
- Running `docker run` with free-form arguments, and a shell inside containers. Access to Docker is equivalent to administrator access in the VM, so the panel only offers the restricted actions above.
- Installing, creating, or deleting volumes and networks from the panel.

## Apps (catalog)

The **Apps** tab is a catalog of ready-to-install Docker apps, similar to an app store in a hosting panel. The list is a table with a search box, a single-row category tab strip (monitoring, database, developer, productivity, network, storage, and the **Installed** tab; the tabs can be scrolled sideways), and pages (8 apps per page). Search also matches categories. Each row shows an estimated RAM figure from the manifest (an estimate, not a measured size) so you know before installing; on a Mac with limited RAM, not every app should run at the same time.

**Nothing runs until you press Install.** The catalog is only a list; installing is a separate action.

### Built-in catalog contents (curated)

| Category | Apps |
|---|---|
| Monitoring | Uptime Kuma |
| Database | pgAdmin, phpMyAdmin, Redis Insight |
| Developer | Gitea, Mailpit |
| Storage | RustFS (local S3) |
| Productivity | Vaultwarden, n8n |
| Network | AdGuard Home |

ScopeWeaver is in the catalog too. It is built from source, not from a ready-made image.

The apps in the table use ready-made images. All apps have ports only on `127.0.0.1` and an `https://<name>.lab` site that is reachable only through Tailscale. Passwords and keys are generated randomly at install time and written to the app's `.env` (mode 600). App-specific notes (first login, extra ports) appear in the Install dialog and on the card once it is running.

Deliberately **not** included: apps that need Docker socket access (e.g. Portainer, Dozzle) because that is equivalent to root access; the panel's security policy rejects mounting `docker.sock`. The container list and logs are already in the Containers tab. MinIO is also absent because its official image has been discontinued by its maker; RustFS is used as the replacement.

### Install and remove

- **Install**: choose a version from the closed list in the manifest (versions are pinned, not `latest`), then the panel prepares the compose file and `.env`, downloads the image, starts the container, creates the nginx site, and tests that the app responds. If the network interrupts a download, the panel retries automatically. Installation runs in the background: it is safe to close or reload the page, and progress is visible in the job tray (bottom right corner) and in the **Activity** menu (see the Background jobs section in the Account and security chapter). Source-based apps (e.g. ScopeWeaver) fetch a release from GitHub and build it; that can take 10 to 20 minutes and about 3 GB.
- **Remove**: the container and site are deleted, but the data, `.env`, and volumes are **kept** so it can be installed again quickly. Tick **Also delete all data** (you must retype the app id) to delete the volumes, image, and folder permanently.
- **Update**: when there is a new release, the app appears on the **Updates** page, under the **Apps** filter. See Updating apps below.
- An app that has stopped has a **Start** button. One that was removed with its data kept has a **Delete data** button.
- API keys (for example the 9Router key) are filled in yourself in the app's `.env` file, not through the panel. For ScopeWeaver, also fill in the model name (`SCOPEWEAVER_LLM_MODEL`). After filling them in, restart from the Compose projects tab.
- Only install security apps such as ScopeWeaver to test your own systems or ones you have written permission for.

### Updating apps

The **Updates** page offers new releases of the installed catalog apps, under the **Apps** filter. For ScopeWeaver the version is read from its releases on GitHub; changes that are not released yet are not offered. For apps that use a ready-made image, the version follows the catalog, so a new one shows up after MacPanel itself is updated.

While Docker is off, the button says **Start Docker**. Once Docker runs, **Upgrade** appears in the same place. Docker stays on after the update; turn it off again on the **Docker** page when you do not use it.

1. The new version is built or downloaded first, while the old one keeps running.
2. The app stops for a moment and its data is copied to `backup/docker-update` in the MacPanel folder. The last two copies of each app are kept.
3. The new version starts and is tested. If it does not answer, the code, image and data of the old version come back as they were.

`.env` is not changed. Changes you made yourself to the compose file or Dockerfile that came with the app are not carried over to the new version, and neither are programs that were installed inside the container. If the Mac goes down during an update, run it again: the old version is put back first. The copy is on the same disk, so you still need ordinary backups. Apps from extra catalog sources are only shown, without a button, because you have to review their content first.

### Extra catalog sources

You can add a Git repo containing other apps (the **Extra catalog sources** card below the list). Each app is two files: `<id>.json` (name, description, category, port, tag list, `.env` variables) and `<id>.compose.yml` (uses `{tag}` and `{port}`). Because the content comes from a third party, the rules are strict:

- The address must be `https`, with no username or password, and not a raw IP.
- Only the **image** type (no code to build and no patches). Built-in apps cannot be overridden.
- The folder and site are forced to equal the id, ports 1024 to 65535, variable names are restricted, and file sizes are limited. Entries that violate these are rejected and the reason is shown.
- The app is marked **Unverified**. Before installing, the dialog shows the image, ports, volumes, and `.env` variable names, and you must tick an agreement. The panel's security policy is still checked at install time (ports only on `127.0.0.1`, no privileged, no `docker.sock`), and catalog apps may only use their own folder, volumes, and networks.
- Removing a source does not touch apps already installed from it.

Trust only repos you know or have read. Images referenced by a manifest still come from public registries.

From Terminal: `macpanel docker app list|versions|inspect|install|remove|source`.

## Troubleshooting

- **Docker is not running after the Mac restarts**: the **Start automatically** switch on the Docker page controls whether Docker (the Colima VM, 4 GB RAM) comes up by itself after you log in on the Mac. By default it is **Off** so RAM is not used unnecessarily. Turn it on if you run containers that must always be up. This setting does not start or stop Docker right now, and it asks for re-verification. From Terminal: `macpanel service autostart docker on|off|status`.
- **Docker is not running**: press **Start Docker** on the Docker page (the first start can take a few minutes); logs are in the Apps menu and at `~/Library/Logs/colima.log`.
- **Compose rejected by policy**: the message names the service and the offending line; change the file according to the list above.
- **VM disk full**: on the Images tab, delete images you no longer use with **Remove** on their row. **Clean build leftovers** only clears images without a name. Old build cache is cleared under **System > Disk space**.
