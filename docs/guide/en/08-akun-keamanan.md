# Account and security

## General settings
The **Settings** menu (System group) contains:
- **Panel name**: shown on the login page, the side menu, and the tab title. Only an admin can change it.
- **Theme**: Follow system, Light, or Dark for the device in use (saved in the browser). An admin can also set a default theme for devices that have not chosen one.
- **Style**: seven ready-made looks in Settings > Appearance: Studio (warm grey tool, one signal orange), Terakota (brown sidebar, clay accent), Laut Malam (navy and brass, monospaced numbers), Technical Paper (default, editorial), Workshop (bold, thick lines), Engine Room (instrument-like), and Frosted Glass (modern, soft). Each style has a light and a dark version. A style only changes colors, fonts, and shapes; the menu layout and functions do not change.
- **Accent color**: choose from eight colors or your own. The color is adjusted automatically (darker or lighter) so text stays readable in the chosen style and mode, so any color is safe to use. The style, accent, and mode choices are saved in that device's browser only.
- **Panel logo and favicon**: choose one of 17 icons (which follow the accent color) or upload your own image (PNG, JPG, or WebP, maximum 2 MB). The image is cropped square and scaled down to 128 px; SVG is not accepted. The logo appears in the side menu and on the login page, and the browser tab icon (favicon) changes with it. Saved in that device's browser only.
- **Password**, **2FA**, and **API tokens** (see below). Active sessions, sign-in history, and trusted devices are on the **Security** page.

All of this can also be controlled from Terminal on this machine:
```
panel settings get
panel settings set name "Nama Panel"
panel settings set theme system|light|dark
```

## Login
- Passwords are stored with argon2id. Repeated wrong attempts temporarily lock the account and the IP address.
- A TOTP code (Google Authenticator or similar) is requested at login. Each code can only be used once.
- During initial setup, the TOTP key and 10 recovery codes are shown **once**. Keep them somewhere safe (a password manager). Each recovery code is valid only once.

## Turning 2FA on and off
In **Settings**, the *Two-step verification (2FA)* card:
- **Turning off** requires your password and a current 6-digit code (or one recovery code). All other sessions are signed out and all trusted devices are revoked. After that, the account signs in with only a username and password.
- **Turning on** asks for your password again, creates a new TOTP key, then asks for one code to confirm the authenticator app is set up correctly. Once active, 10 new recovery codes are shown **once**; the old codes no longer work.
- Turning off 2FA lowers security. It is only recommended if access to the panel is already restricted to a private network and you accept the risk.

From Terminal on this machine:
```
panel user 2fa off <nama>
panel user 2fa on <nama>       # shows the TOTP key and recovery codes once
panel user passwd <nama>       # change the password; all sessions are revoked
```

## Trusted devices
On a full login, tick **Trust this device**. That device then only needs a username and password for 30 days.
- Each account has a maximum of 10 trusted devices.
- A new session from a trusted device still asks for password re-verification for dangerous actions.
- Revoke one or all devices on the **Security** page. Changing the password or deleting the account revokes all of them.
- Risk: a person who holds a trusted device and the password can sign in without a 2FA code until that device is revoked.

## Security page
The **Security** menu (System group) has four cards. Profile only links here.

**Active sessions.** Every browser signed in to your account: browser and operating system (read from the User-Agent), the tailnet device name when the IP belongs to a known device, IP, sign-in time, and last activity. The session you are using is marked **This device** and cannot be signed out from the list; use **Sign out** in the profile menu. **Sign out** ends one other session, **Sign out all except this one** ends all of them. Both ask for your password again if you have not confirmed it in the last 15 minutes and are recorded in Activity (`session_revoke`, `session_revoke_others`). Values that are not recognized are shown as `-`, not guessed.

**Sign-in history.** Records from the last 90 days of the audit trail: succeeded (password + 2FA, without 2FA, or trusted device), wrong password, wrong 2FA code, blocked after too many attempts, and signed out. Filter by result; the list loads 25 records at a time. Each row shows the time, result, account name tried, IP with the tailnet device name, and browser. Admins see all accounts, including account names that were tried but do not exist; read-only accounts see only their own history. Older records (from before this feature) have no browser data and show `-`.

**Trusted devices.** As above: revoke one or all.

**Devices allowed to open the panel** (admin only). Limits the panel to the checked tailnet devices; other devices on the tailnet get 403 from nginx. This Mac mini and local access (127.0.0.1, ::1) are always allowed. Safeguards:
- The device you are using cannot be removed from the list (so you cannot lock yourself out), and the list cannot be empty.
- Saving asks for your password again. The old file is kept as a dated backup in the nginx folder (latest 10), the new list is written atomically, then `nginx -t` and a reload run. If either fails, the old file is restored automatically.
- Changes are recorded in Activity (`panel_access_set`, or `panel_access_enable` the first time it is turned on).
- If the panel still uses the general tailnet restriction, the card shows **Not enabled**: every tailnet device is checked, and **Enable** replaces that restriction in the panel config with this list (with the same safeguards).
- If the tailnet device list cannot be read, or the panel config is not recognized, the card only shows the state and changes nothing.
- Addresses in the list that are not current tailnet devices (for example a device removed from the tailnet) are listed separately and can be kept or dropped.

### Sign-in alerts
Alerts appear under the **Alerts** button in the top bar and, when notifications are on, are sent to your phone:
- **Repeated failed sign-ins**: 5 or more wrong passwords or 2FA codes within 15 minutes (all accounts). If any attempt was refused because of a lockout, the alert becomes important. It clears itself after 15 minutes without new attempts.
- **Sign-in from a new device**: a successful sign-in from an IP the account has not used before. Only once per device; an account's first sign-in is the baseline, and earlier sign-ins in the audit trail count as known devices. Shown for 24 hours, or until you choose **This was me** on the Security page.

## Re-verification for dangerous actions
Actions such as deleting a site or database, viewing credentials, changing configuration, and installing apps ask for your **password again**. Once it is correct, other actions go through without asking again for 15 minutes. Wrong guesses are subject to the same rate limiting as login. Delete actions also ask you to retype the name.

## Roles
- **Admin**: all actions.
- **Viewer** (read-only): can only view; cannot change anything and cannot see credentials. A Viewer can still manage their own account: password, 2FA, and trusted devices.

## Managing users
The **Users** menu (admin only):
- **Add user**: choose a name and a role. The panel creates a **temporary password** (shown once). Hand it over through a secure channel.
- Each account shows its **last sign-in** and the number of **active sessions** (not expired and not idle for more than 30 minutes).
- On first sign-in, a new account can only **change the password** (and set up 2FA); all other menus are locked until the password is changed. A new account does not use 2FA yet; its owner turns it on themselves in Settings.
- **Manage** an account: change the role, disable or enable it, reset the password (temporary, must be changed), turn off 2FA (e.g. lost phone), and delete (retype the name).
- Changing the role, resetting, or disabling signs out all sessions and revokes that account's tokens and trusted devices.
- Safeguards: none of these can be done on your own account, and at least one active admin must always remain.
- All actions require re-verification, are recorded in Activity (without passwords), and are not available via API token.

## Managing accounts (from Terminal on this machine)
```
panel user add [--role admin|viewer] <nama>
panel user list
panel user role <nama> admin|viewer
panel user rename <lama> <baru>
panel user disable|enable <nama>
panel user reset <nama>        # temporary password, shown once
panel user remove <nama>
panel audit verify
```
Adding an account shows the TOTP key and recovery codes only once. Change your own password from the account menu in the panel.

## Activity log
The **Activity** menu records every action: who, what, when, and from which IP. Records are cryptographically linked so that silent changes or deletions can be detected.

### History storage
The panel's history **does not pile up without limit**: the panel trims it by itself about every two hours. The **History storage** card at the bottom of the Activity page shows the size of the panel database, plus the number of records, the oldest date, and the retention of each kind (audit trail, process history, system metrics, network metrics, connection quality, hardware readings).

- The **audit trail** is kept for 365 days and the **process history** for 90 days by default; both always keep the newest records (at least 1000 and 200 rows) so they never go empty. Network and hardware metrics stay at 7 days and cannot be changed.
- An admin can change the audit retention (**90 to 3650 days**; the lower limit protects the security trail) and the process history retention (**7 to 3650 days**). A corrupt or out-of-range value falls back to the default, never to a value that deletes more.
- A shorter retention only takes effect at the next trim. The **Delete now** option trims immediately and asks for typed confirmation because the deletion is permanent. Jobs that are running or queued are never deleted. A change needs re-verification and is recorded in Activity (`retention_set`).
- **Manual deletion** (admins only, with re-verification; every deletion is recorded in Activity):
  - **Processes and history**: the trash icon on each row deletes one entry with its output. **Delete failed** (failed, timed out, interrupted) and **Delete all finished** delete in bulk after you type `delete`. Queued or running processes cannot be deleted.
  - **Audit**: entries cannot be deleted one by one, because each entry is locked to the previous one with a hash. **Trim old audit log** under the Audit table drops every entry before a chosen date, always from the oldest end, so the hash chain can still be verified. The newest entry is always kept, and the trim itself is recorded as a new entry (`audit_prune`).
- Application log files (nginx, databases, and so on) are managed separately by the daily `logrotate` outside the panel, not by this card.

### Background processes and history
Long actions (installing or removing a Docker app, installing PHP or a runtime, backups, updates, changing the database version, deploys) run in the background, not in a browser tab. Closing or reloading the page **does not cancel them**.

- **The Processes button in the header** (list icon, next to the theme button) shows a badge with the number of queued or running processes (the icon spins while any exist). Clicking it opens the **Processes and history** popover with the tabs **All, Running, Queued, Done, Failed, Timeout** and their counts (the Interrupted status is included in the Failed tab). The first tab opened is Running or Queued if there are any. Each row shows the name, time, duration, status, and the latest output line if it is still running; clicking a row opens full details. The list contains the 50 most recent processes plus all that are still active, refreshed every 3 seconds while open; **All activity** opens the full history with search. It can be operated with the keyboard: left/right arrows switch tabs, Esc closes.
- **The process tray** (bottom right corner) shows each queued or running process: the name in plain language, how long it has been running, and the latest output line (e.g. image layer download). After the page is reloaded or opened from another device, the tray reloads the processes that are still running. Successful ones disappear on their own; failed ones stay visible until you close them.
- **Queued**: long actions run one at a time. The second action has the status **Queued** (with an explanation) until the first finishes, then changes to **Running**.
- **Activity > Processes and history** is a table of all processes: time, name, user, status, and duration. The **Details** button opens the full output, the time spent waiting in the queue, the exit code, and a copy button; for processes that are still running, the output updates live. Shortcuts: Failed, Queued, Running, Timeout.
- **Interrupted**: if the panel is restarted while a process is running (e.g. when the panel is updated), that process is cut off and marked Interrupted. Run the action again; installs are safe to repeat.
- Process output is redacted of passwords and tokens, and image download logs are condensed (one line per layer) so the history does not bloat.

## Security model in brief
- The panel only listens on loopback and is only exposed through nginx to the private network.
- The panel does not use a shell and does not run `sudo`; it only calls `lab` commands with validated arguments.
- There is no web terminal or file manager.
- Database passwords are never sent to the screen unless you request them through a verified action.

## Quick search

The **Search** box in the top bar opens a search for pages and tabs (e.g. "tailscale", "clean cache", "crontab"), sites, services, databases, tasks, and document titles. Shortcuts: `Ctrl K` (or `Cmd K` on a Mac) from anywhere, or `/` when you are not typing. Arrows select, Enter opens, Esc closes. Site and service data is loaded when the search is opened and cached briefly; admin-only pages do not appear for the read-only role.

## Language

The panel is available in Bahasa Indonesia and English. Choose the language from the profile menu (top right corner), the Profile page, or the login screen. The choice is saved to your account so it follows you to other devices; on the login screen it is only remembered in this browser.

The order of resolution: the account's choice, then the browser language, then Indonesian. The interface, this guide, dates and times, hardware/network/service-exposure alerts, and the disk cleanup catalog follow the chosen language. What is still in Indonesian: error messages and output generated by the server (including the contents of install logs and the results of `lab` commands) and phone notification messages. Text that has no translation yet is shown in Indonesian.

Adding a language (for contributors): copy `ui/src/i18n/locales/id.ts` to `locales/<kode>.ts`, translate the values (do not change keys or `{placeholder}`), then register one line in `LOCALES` in `ui/src/i18n/index.ts`. Keys ending in `.one` are used for the singular form when a language distinguishes it. The `i18n.test.ts` test ensures every language has the same keys and placeholders as the base language.
