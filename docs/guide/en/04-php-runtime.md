# Runtimes

## PHP
Several PHP versions (8.2 and newer) can be installed side by side. Each site chooses its own version, and each version has its own PHP-FPM pool. New series appear under **Updates**, New versions tab, once Homebrew has them.

### PHP version for web and terminal
- **Web**: set per site (the FPM socket in its configuration). A summary appears on the **Default PHP version** card.
- **Terminal (CLI)**: the `php` command picks a version through a shim, in this order: a `.php-version` file in that folder or above it, then the MacPanel site whose folder contains that folder (so it matches the web), then the **global default** set on that card.
- Several versions stay installed side by side; only the `php` command picks one. Commands with a number, such as `php8.4`, always use that version.
- Enable it once in Terminal: `macpanel php shims` (adds one PATH block to `~/.zshrc` with a backup; undo with `macpanel php shims --remove`). Then open a new terminal. Check with `macpanel php which`.
- Only interactive zsh terminals use the shim. Workers and cron jobs use the version you choose in their form; choose the same version as the site. Without a choice they use Homebrew's default `php`, as non-interactive scripts do.

### Managing one PHP version
In the **Runtimes** menu, install or remove PHP versions. A version still used by a site (paused and Apache sites included), a worker, or a cron job cannot be removed. Press **Manage** on a version to configure it:
- **Extensions**: toggles for PECL extensions (redis, apcu, xdebug, imagick, and others). Extensions bundled with Homebrew PHP are already compiled in and cannot be turned off.
- **Settings**: common values such as `memory_limit`, `upload_max_filesize`, `max_execution_time`, and the FPM pool (process mode and `pm.max_children`, with a consistency check). They apply to websites, not to the terminal. If you stopped PHP-FPM for that version, its settings and extensions are still saved and apply once you start it.
- **FPM and log**: restart FPM for that version and read its log.

Terminal limits (e.g. `memory_limit` for a large test suite) are set with an `.ini` file in `/opt/homebrew/etc/php/<version>/conf.d/`, for example `zz-lab-memory.ini`. FPM pool values still override it for websites.

**Composer** is installed and updated from the same page. Per-project composer commands are in the site's Deploy tab.

## Runtimes
Node, pnpm, Go, and Python are managed by `mise`. This menu shows the installed versions and lets you install other versions or change the default. A version used by a project cannot be removed. Installation runs in the background; progress appears in the bottom-right corner.

If `mise` is missing, this page shows one card with an **Install mise** button (from Terminal: `macpanel setup mise`). Once it is installed, a card for each runtime takes its place.

## Workers and cron
The **Workers and cron** menu replaces Supervisor and crontab, and runs on top of launchd.
- **Worker**: always-on processes that are restarted automatically (Laravel queues, bots, and the like). Set the working folder, command, PHP version, and number of processes.
- **Cron**: scheduled tasks: every N minutes or hours, daily, weekly, monthly, when the Mac starts (after login), or a 5-field cron expression.
- **Type**: PHP, Node, and Python (one command), Shell (a zsh script of several lines), or Visit URL. Shell scripts run unrestricted as your account, so only paste scripts you understand.
- **Edit** (the pencil) opens what the task has now: command or script, folder, PHP version, number of processes, and schedule. Only what you change is replaced; its environment variables stay. A worker is restarted after you save. If the new version cannot be loaded, the old one is put back. The name cannot be changed. Only admins can open a task, because its script can hold a password.
- **Pause** stops a task, and it stays off after the Mac restarts too, until you press **Turn on**. Tasks restored from a backup are also saved turned off.
- A cron job that failed, and a worker that keeps stopping, appear under the **Alerts** bell and are sent to your phone when notifications are set up (see the chapter Monitoring).
- The log for each worker and cron job can be viewed from the same page (the **Log** button). The viewer is the same everywhere in the panel: filter by word, the last 100 or 500 lines, **Follow** to reload every 3 seconds, copy, and download.
- **Last result** says **Succeeded** or **Failed** with the exit code. The **Last run failed** filter lists the cron jobs to check, and **Run now** runs a cron job outside its schedule.
- The **Type and command** column shows the task type (icon) and its short command, for example `php artisan schedule:run`; hover to see the full path.

### Suggestions for Laravel projects

The **Laravel projects** card below the list inspects your Laravel sites and gives suggestions. Nothing is created automatically.
- A project is recognized from an nginx site whose folder contains `artisan`. What is read: whether the code has scheduled tasks, the value of `QUEUE_CONNECTION` (only that value is read from `.env`), and whether any code dispatches jobs to a queue.
- A **Scheduler (cron)** is needed only if the code has scheduled tasks. The **Suggested** status means there are tasks but no `schedule:run` cron every minute yet; the primary button creates it.
- A **Queue worker** is needed only if `QUEUE_CONNECTION` is not `sync` and some code dispatches jobs. With `sync` or without jobs, the status is **Not needed**.
- For items marked **Not needed**, a subtle **Create manually** button is available if you still want to create one. **Exists** means a similar task is already registered.
- Each button opens a confirmation dialog showing the name, folder, command, and schedule; creating requires re-verification. Tasks run through launchd after you log in on the Mac.
