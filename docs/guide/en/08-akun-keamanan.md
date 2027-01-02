# Account and security

## General settings
The **Settings** menu (System group) has five tabs.

**General**
- **Panel name**: shown on the login page, the side menu, and the tab title. Only an admin can change it.
- **Theme**: Follow system, Light, or Dark for the device in use (saved in the browser). An admin can also set a default theme for devices that have not chosen one.
- **Style** (Appearance card): six ready-made looks (Studio by default, Konsol, which is neutral, Repo with title bars on its boxes, Mainframe with square corners, Terakota, and Laut Malam), each with a light and a dark version. A style only changes colors, fonts, and shapes; the menu layout and functions do not change. A device that has already chosen a style keeps its choice.
- **Accent color**: choose from eight colors or your own. The color is adjusted automatically (darker or lighter) so text stays readable in the chosen style and mode, so any color is safe to use. The style, accent, and mode choices are saved in that device's browser only.
- **Panel logo and favicon**: choose one of 17 icons (which follow the accent color) or upload your own image (PNG, JPG, or WebP, maximum 2 MB). The image is cropped square and scaled down to 128 px; SVG is not accepted. The logo appears in the side menu and on the login page, and the browser tab icon (favicon) changes with it. Saved in that device's browser only.
- **Installation health**: the parts of MacPanel that are ready, and the ones that still need you.

**Domains**
- **Local domain**: the suffix of site addresses, and **Public domain** to open sites to the internet on a domain of your own (see the Websites chapter).

**Notifications**
- **Phone notifications**, **Telegram**, the **weekly summary**, and the **alert thresholds** for temperature and memory (see the Monitoring chapter).

**API tokens**
- Tokens for AI agents and automation (see the API and AI agents chapter).

**About**
- The version of MacPanel and how to uninstall it.

Display name, avatar, password, and 2FA are in **My profile** (the profile menu in the top right corner). Active sessions, sign-in history, and trusted devices are on the **Security** page.

The name, the default theme, and the automatic sign-out time can also be set from Terminal on this Mac. The `panel` program is not on the PATH, so create an alias first (this applies to every `panel` command in this guide):
```
alias panel=~/MacPanel/server/panel/panel
panel settings get
panel settings set name "My Panel"
panel settings set theme system|light|dark
panel settings set session-idle 15|30|60|240|720   # minutes
```

## Login
- Passwords are stored with argon2id.
- Wrong attempts are limited per 15 minutes: 5 for one account from one IP address, 20 for one account from all addresses, and 10 from one IP address. 2FA codes are limited to 5 per account. Trusted devices and sessions that are already signed in have their own count, so guesses from elsewhere do not lock them. Changing that account's password clears the lock.
- The panel signs out on its own after 30 minutes without use, and at most 12 hours after sign-in. Admins can change the time on the **Security** page.
- One minute before that, a warning appears with a **Stay signed in** button. Typing or clicking in another panel tab counts as use. Running jobs are not interrupted, and after you sign in again the page you had open comes back.
- With 2FA on, a TOTP code (Google Authenticator or similar) is requested at login. Each code can only be used once.
- During initial setup, a QR code with the 2FA key and 10 recovery codes are shown **once**. Keep the recovery codes somewhere safe (a password manager). Each recovery code is valid only once.

## Turning 2FA on and off
In **My profile**, the *Two-step verification (2FA)* card:
- **Turning off** requires your password and a current 6-digit code (or one recovery code). All other sessions are signed out and all trusted devices are revoked. After that, the account signs in with only a username and password.
- **Turning on** asks for your password again, then shows a QR code with a new key. Scan it with the authenticator app on your phone, then type the 6-digit code that appears there. Once active, 10 new recovery codes are shown **once**; the old codes no longer work.
- **The panel is open on the same phone** as the app, so there is nothing to scan: press **Copy** next to the key, then choose "Enter a setup key" (time-based type) in the app.
- Turning off 2FA lowers security. It is only recommended if access to the panel is already restricted to a private network and you accept the risk.

From Terminal on this Mac:
```
alias panel=~/MacPanel/server/panel/panel
panel user 2fa off <name>
panel user 2fa on <name>       # shows a QR code, the key, and recovery codes once
panel user passwd <name>       # change the password; all sessions are revoked
```
The QR code in Terminal needs a window that is wide enough; a narrow window shows only the key. Add `--lang en` for output in English.

## Trusted devices
On a full login, tick **Trust this device**. That device then only needs a username and password for 30 days.
- Each account has a maximum of 10 trusted devices.
- A new session from a trusted device still asks for password re-verification for dangerous actions.
- Revoke one or all devices on the **Security** page. Changing the password or deleting the account revokes all of them.
- Risk: a person who holds a trusted device and the password can sign in without a 2FA code until that device is revoked.

## Security page
The **Security** menu (Access and security group) has four cards. Profile only links here.

**Active sessions.** Every browser signed in to your account: browser and operating system, the Tailscale device name when it is known, IP, sign-in time, and last activity. The session you are using is marked **This device**; to end it, use **Sign out** in the profile menu. **Sign out** ends one other session, **Sign out all except this one** ends all of them. Both ask for your password again if you have not confirmed it in the last 15 minutes, and are recorded in Activity.

Below the list, admins choose **Sign out automatically after**: 15 minutes, 30 minutes (default), 1 hour, 4 hours, or 12 hours. The choice applies to every account, right away to sessions that are already open, and asks for the password again.

**Sign-in history.** Records from the last 90 days of the audit trail: succeeded (password + 2FA, without 2FA, or trusted device), wrong password, wrong 2FA code, blocked after too many attempts, and signed out. Filter by result; the list loads 25 records at a time. Each row shows the time, result, account name tried, IP with the Tailscale device name, and browser. Admins see all accounts, including account names that were tried but do not exist; read-only accounts see only their own history. Older records (from before this feature) have no browser data and show `-`.

**Trusted devices.** As above: revoke one or all.

**Devices allowed to open the panel** (admin only). Limits the panel to the checked Tailscale devices; other devices on your Tailscale get 403 from nginx. This Mac and local access (127.0.0.1, ::1) are always allowed. Safeguards:
- The device you are using cannot be removed from the list (so you cannot lock yourself out), and the list cannot be empty.
- Saving asks for your password again. The old file is kept as a dated backup in the nginx folder (latest 10), the new list is written atomically, then `nginx -t` and a reload run. If either fails, the old file is restored automatically.
- Changes are recorded in Activity (`panel_access_set`, or `panel_access_enable` the first time it is turned on).
- If the panel still uses the general Tailscale restriction, the card shows **Not enabled**: every device on your Tailscale is checked, and **Enable** replaces that restriction in the panel config with this list (with the same safeguards).
- If the Tailscale device list cannot be read, or the panel config is not recognized, the card only shows the state and changes nothing.
- Addresses in the list that are not current devices on your Tailscale (for example a device removed from Tailscale) are listed separately and can be kept or dropped.

### Sign-in alerts
Alerts appear under the **Alerts** button in the top bar and, when notifications are on, are sent to your phone:
- **Repeated failed sign-ins**: 5 or more wrong passwords or 2FA codes within 15 minutes (all accounts). If any attempt was refused because of a lockout, the alert becomes important. It clears itself after 15 minutes without new attempts.
- **Sign-in from a new device**: a successful sign-in from an IP the account has not used before. Only once per device; an account's first sign-in is the baseline, and earlier sign-ins in the audit trail count as known devices. Shown for 24 hours, or until you choose **This was me** (**Recognized** for another account) on the Security page.

## Re-verification for dangerous actions
Actions such as deleting a site or database, viewing credentials, changing configuration, and installing apps ask for your **password again**. Once it is correct, other actions go through without asking again for 15 minutes. Wrong guesses are subject to the same rate limiting as login. Delete actions also ask you to retype the name.

## Roles
A role sets what an account may do. Its sites and databases are chosen in each account.

Two built-in roles cannot be changed:
- **Admin**: all actions.
- **Read-only** (`viewer` in Terminal): can only view; cannot change anything, see credentials, or read the logs of apps, workers, cron jobs and containers. Buttons and fields that change something stay visible but cannot be used; the banner at the top of the page says why. Searching, filtering, opening, copying and reloading still work. Activity shows everything except the sign-ins of other accounts. Attempts with a mistyped name are hidden too, because that name can be a password. A read-only account can still manage its own account: profile, password, 2FA, sessions, and trusted devices.

### Your own roles
Open **Users**, the **Roles** tab, then **Create role**. Start from an empty role or copy one, turn on its rights, and choose the role when you add or manage an account. Two examples are included, which you may change or delete: **Manager** and **Deploy**.

| Right | What it allows |
|---|---|
| **View sites, logs, and traffic** | Opens the pages of the chosen sites. The other Website rights need this one |
| **Deploy** | Gets the latest code and runs it, goes back to an older version, sets up Laravel |
| **Settings and nginx config** | Domains, PHP version, access, rewrites, SSL, error pages, maintenance mode, nginx config, pausing the site |
| **Contents of .env** | Reads and changes `.env` |
| **Test copies** | Creates, updates, and deletes copies on the Branches tab |
| **Webhook** | Sets up automatic deploys. Needs the Deploy right, because every push runs a deploy |
| **Queue** | Views failed Laravel jobs, retries them, or deletes them |
| **Backup and restore** | Makes database dumps and restores them |
| **Database passwords and users** | Views and changes passwords, manages database users |
| **View the sign-in history of all accounts** | Without this right, people only see their own history |

- What is not part of the role is not shown: the account only sees the menus, tabs, and buttons that it may use.
- When the rights of a role change, its accounts have to sign in again.
- **Disable role** signs out all its accounts, and they cannot sign in until the role is enabled again. Its rights, sites and databases are kept. A role that is still in use cannot be deleted.
- New rights in later versions always start turned off in roles that already exist.

Limits that apply to every role you make:
- **Always admin only:** accounts and roles, adding, removing and cloning sites, opening a site to the internet, **Under attack**, isolation, the WAF, the network, outgoing connections of test copies, SSH keys, workers and cron, and updates.
- The type, folder and port of a site are locked, also in the nginx config and when restoring an older version; only an admin can add a domain outside the local suffix.
- Copying data into a test copy and restoring a database only work for the databases you picked, even when `.env` names another one.
- These accounts have no API tokens.

Only give rights marked **Risky** to people you trust. A deploy runs the project's code with your Mac account, so whoever can change that code can read other files on this Mac. Isolating the site narrows this, but not for a static site: its build always runs without isolation. When you choose sites for an account, sites that are not isolated are marked.

**Operator** accounts from before version 1.18.0 get the role **Manager**, with the same rights, sites and databases. If the panel goes back to a version before that, rights and disabled roles are unknown to it: these accounts become full operators of the sites that were picked for them, and accounts whose role is disabled can sign in again. Disable the accounts themselves first if that must not happen.

## Managing users
The **Users** menu (admin only):
- **Add user**: choose a name, a role and, for a role of your own, its sites and databases. The panel creates a **temporary password** (shown once), or you enter one yourself (at least 12 characters). Hand it over through a secure channel.
- Each account shows its **last sign-in** and the number of **active sessions** (not expired and not past the automatic sign-out time).
- On first sign-in, a new account can only **change the password** (and set up 2FA); all other menus are locked until the password is changed. A new account does not use 2FA yet; its owner turns it on in My profile.
- **Manage** an account: change the role, disable or enable it, reset the password (temporary, must be changed), turn off 2FA (e.g. lost phone), and delete (retype the name).
- Changing the role, resetting, or disabling signs out all sessions and revokes that account's tokens and trusted devices.
- Safeguards: none of these can be done on your own account, and at least one active admin must always remain.
- All actions require re-verification, are recorded in Activity (without passwords), and are not available via API token.

## Managing accounts (from Terminal on this Mac)
```
alias panel=~/MacPanel/server/panel/panel
panel user add [--role admin|viewer] <name>
panel user list
panel user role <name> admin|viewer
panel user rename <old> <new>
panel user disable|enable <name>
panel user reset <name>        # temporary password, shown once
panel user remove <name>
panel audit verify
```
Adding an account shows a QR code, the key, and recovery codes only once. Change your own password in **My profile**.

Your own roles cannot be chosen from Terminal: do that on the **Users** page, because the sites and databases are chosen there too. `panel user role` ends all sessions of that account and revokes its API tokens. `panel token create` only accepts admin and read-only accounts, and a token for a read-only account always has the scope `read`.

## WAF
The **WAF** menu shows suspicious requests to your sites: the kind, the IP address, the site and the time. Its rules recognize looking for secret files (`.env`, `.git`), SQL injection, script injection, attempts to leave the site folder, attempts to run commands, and scanning tools.

On the **Per site** tab you choose what happens to the attacks that these rules recognize:

- **Log only** (default): attacks are logged in the Summary, but not refused. When no ordinary request shows up for a few days, change it to **Block**.
- **Block**: attacks are refused and logged.
- **Off**: attacks are not looked for, and the limits per visitor and for sign-in do not apply. The block list still applies, and visits are still counted in Analytics.

The rest of this menu:

- **Limit per visitor** refuses (429) an IP that asks faster than you chose. **Limit sign-in attempts** allows 10 submissions a minute to the usual login pages.
- The **Block list** tab holds whom you refuse or allow yourself. It takes effect at once, whatever is chosen under **Per site**, on all sites or only on the sites that you choose. Press **Add to the list** to fill it in. Blocking the same thing for another site adds that site to the existing row. Every row says how many requests it refused. You can block:
  - An **IP address** or a range. An address can also be **always allowed**: it is not checked by the rules and not limited. One address can have two entries: one for all sites and one for chosen sites, for example blocked on all sites but allowed on `toko`. On that site the entry for chosen sites wins. Every entry has its own row, and **Remove** takes away that row only. This Mac itself cannot be blocked, and the address of the device you are using can only be blocked on chosen sites.
  - A **browser (user agent)**: a part of the name is enough, for example `AhrefsBot`. Good against bots, but the name is easy to fake.
  - A **page address**: `/admin` closes that page and everything below it, `/*.sql` closes all `.sql` files. An IP that is always allowed can still open them.
  - A **country**: block one, or choose **Only these may enter**. The country is only known for visitors through public access, because Cloudflare names it.
  - A MAC address cannot be used: it is never sent over the internet.
- **Recent visitors** shows the addresses that really opened your sites in the last 24 hours, with a **Block** button. Use this list instead of a page like whoer.net: there you may be seen with an IPv4 address while you reach your site over IPv6. Through `.lab` the address is the Tailscale address of the device.
- For a visitor with an IPv6 address, the **Block** button offers its /64 range first, because a device often changes its address inside it. When you type an address on the **Block list** tab yourself, only that address is blocked; write the range if you need it, for example `2001:db8:1:2::/64`. Addresses of a VPN such as WARP are shared and change, so blocking one does not keep somebody out for good.
- **Not covered** means that a site has nginx settings of its own and is missed by the WAF. Press **Cover them**: one line is added to its settings, nginx checks it, and a copy of the old settings is kept.
- **The old WAF settings were damaged** appears when the settings file, or a part of it, cannot be read, for example after an editing mistake. The parts that are still right stay in use, and a copy of the old file is kept at the address given there. Check the block list and the settings per site, and fill in what is missing; the message goes away once you add something to the list or press **Close**.
- **Find a request number** (**Summary** tab): a visitor who is refused sees a number on the page. Enter it here to see the address, the page and the reason. A number can be found for as long as the raw log is kept.
- Through public access, the IP that is looked at is the visitor's real one.
- The panel is left out, so that you cannot lock yourself out.
- The **Summary** tab has a chart of what was refused and what was logged, by kind, site, IP, country and the pages tried most often. How long this is kept is set under **Analytics**.

### Form contents
The rules above only look at the page address and the browser name. What visitors send in forms is checked separately, and only at public addresses. Once a site is opened to the internet, the check turns itself on in **Log only**. It never changes to **Block** by itself, also when the WAF rules of that site are on **Block** already.

The setting is on the **Public** tab of each site, on the **Form contents** card. A summary of all sites is under **WAF > Per site**.

- **Log only**: what looks like an attack is logged, but still reaches the app.
- **Block**: what looks like an attack is refused before it reaches the app. A visitor who is refused sees a request number.
- **Off**: form contents are not checked.

**Changing to Block.** An ordinary form can look like an attack too, for example a text editor that sends HTML. So look at **Ready for Block?** on that card first:

1. **What was found** has one row for each page, field and kind of finding. What visitors send is never recorded, only the name of the field. A `*` stands for a number or a code that changes, such as the number of a row in an import.
2. When a row really comes from your site, press **Allow**. Choose **Only this finding**, or **Everything on this page** for a page that does not need to be checked at all. What you allowed is under **What you allow**, and **Check again** takes it back.
3. Wait until it has been checked for 7 days and nothing would be refused any more, then press **Change to Block**.

**What is not checked.** This is passed on to the app, and a part of it is counted under **Passed on without a check**:

- anything over 128 KB
- the contents of uploaded files
- the contents of WebSocket messages
- compressed contents
- a submission with more than 5,000 fields, or one that arrives while the check is busy

**When the check stops**, the site stays open and its form contents reach the app without being checked, also in **Block**. The panel starts it again. When that does not work, you get an alert.

**When the check hangs**, the panel notices because it looks every 15 seconds, and restarts it. Until then visitors may wait a little: at most about 2 seconds per request in **Block**, and 0.2 seconds in **Log only**. After that the request goes on without being checked.

The WAF holds back common attacks. An app with a security hole is still unsafe and has to be fixed.

The check uses Coraza with the rules of the OWASP Core Rule Set.

### Automatic blocking
An address that attacks a public site is blocked for 1 hour, or for 24 hours if it attacks again within 7 days. This is on from the start, and applies whatever is chosen under **Per site**. Its settings are on the **Block list** tab, on the **Automatic blocking** card.

- **The limit** is 20 signs of an attack in 5 minutes. Choose 10 to be stricter, or 50 to be looser.
- **What counts**: attacks that the rules recognize, form contents that look like an attack, failed sign-ins, and pages that do not exist or that you closed. The same page counts once, except for a sign-in. Missing images and style files do not count, and neither do search engines that open old pages.
- **Form contents** count in **Log only** and in **Block**. So that somebody who writes an article is not blocked:
  - What counts is a request with a new kind of finding: one that this address did not send in the last 5 minutes. Somebody who writes repeats the same findings, while an attack tool keeps trying something else.
  - An address is blocked after 10 such requests in 90 seconds, whatever limit is chosen. Next to other signs, forms make up at most half of the limit.
  - Findings in input of more than 100 characters do not count, because attack tools send short input. In **Block** the request is still refused.
  - What you allowed does not count.
  - The same finding from at least 3 visitors on 2 different days, who did nothing else that is suspicious, is marked **Probably ordinary** and no longer counts. This mark opens nothing: the input is still logged, and still refused in **Block** until you allow it.
- **Never blocked automatically**: visits through a `.lab` address or Tailscale, and the addresses that you **always allow**.
- For IPv6 its /64 range is blocked, because a device often changes its address inside it.

Press **Manage** next to an address to see what it did. For forms this is the page, the name of the field and the kind, not what was sent. Then choose:

| Button | What follows |
|---|---|
| **Unblock** | It can open the sites again. Its count starts from zero, and it is blocked again if it attacks again |
| **Always allow** | Never blocked automatically, not checked by the rules, and not limited. For addresses you know, such as your office |
| **Block for good** | Moves to the block list and does not run out |

Turning automatic blocking off lets in every address that it is blocking. Your own block list does not change.

#### Your home's internet connection
A phone or laptop at home that opens the public address of your site comes from the internet address of your home, like any other visitor. The switch **Do not block this home's internet connection** keeps that address from being blocked automatically. It is on from the start.

- **When the panel asks**: only when it is about to block somebody, or when you press **Check now**. It asks Cloudflare which IPv4 address this Mac uses, and remembers the answer for 10 minutes. Nothing else is sent, and no visitor addresses.
- **While the proxy of the panel is on with All apps chosen**, this one question leaves straight over the home connection, because through the proxy the address that is seen is the one of the proxy. It goes only to `1.1.1.1`, without looking up a name. Other apps keep using the proxy.
- **When the address cannot be checked**, nobody is left out. That is the case while the Mac uses another VPN, a Tailscale exit node, WARP for all apps, or Strict mode. When Cloudflare does not answer, the last answer counts for 1 hour at most.
- **If your home was blocked anyway**, press **Check now**. Once its address is known, the block is lifted and recorded in History. A block that you made yourself is never lifted.
- **The other WAF rules still apply** to your home: attacks that the rules recognize, the limit per visitor, and the block list.
- Some internet providers use one IPv4 address for many customers. If yours does, the other customers at that address are not blocked automatically either. Turn the switch off if you do not want that; the stored address is deleted too.
- Over IPv6 this Mac recognizes its home network by itself without asking, and that network is never blocked automatically.

### Known bad addresses
Some addresses are known to be used for crime before they ever reach your site. The **Known bad addresses** card under **WAF > Block list** refuses them on all sites, whatever is chosen under **Per site**. It is off at first, and blocks right away once it is turned on.

| Source | What it has | Chance of blocking the wrong ones |
|---|---|---|
| **Spamhaus DROP** | Networks that were hijacked or are rented for spam and crime | Small |
| **CINS Army** | Addresses that were seen attacking other networks lately | Larger, for example when a home address has a new user |

- Choose one or both. Turning on a source means that you agree to its terms; the card links to them.
- **Never refused**: the internet address of your home that the panel knows, Tailscale, and the addresses that you **always allow**.
- **When a visitor you know is refused**, press **Always allow** under **Recent visitors** or **Latest events**.
- The Mac downloads the lists once a day. **Update now** works 1 hour after the last download at the earliest, as the terms of the sources ask.
- When a download fails, the old list stays in use. The Alerts bell tells you after 2 days, and after 7 days the list is no longer used until it can be downloaded again.
- **The addresses of visitors are not sent anywhere.** They are compared on this Mac. The sources only see the internet address of this Mac when it downloads.
- The lists do not catch attackers who use a home connection, or addresses that nobody knows yet.

### Under attack
For one site that is being flooded with requests. The site stays open, but the browser of every visitor is checked first. Turn it on in the **Public** tab of the site, on the **Under attack** card, and choose for how long: 1 hour, 6 hours, 24 hours, or until you turn it off. With a time limit it ends by itself.

While it is on:

- **Visitors** from the internet see the check page for a moment, then the site opens by itself. Whoever passed is not checked again for 6 hours, unless their internet address changes. Visitors who turned JavaScript off cannot get in.
- **APIs and webhooks** are held back too, because a program cannot get past that page. Add their addresses to **Excluded addresses**, for example `/api` or `/webhook`. An address covers everything below it, and can be added before the mode is turned on.
- **The speed of each visitor is limited**: 20 requests a second after the check, and 5 a second at excluded addresses. Whoever goes faster gets a 429.
- **Search engines** cannot read the site. That is why the panel reminds you when this mode is on for more than 24 hours without a time limit.
- The `.lab` addresses and Tailscale are not checked.

The card shows how many times the check was passed and about how many requests were held back. What was held back does not count as a visit in Analytics.

When the check page does not work, the site stays open and only the limit on the speed holds visitors back, at 5 requests a second. The panel tries to start it again and tells you in the Alerts bell.

**What it cannot do:**

- An attacker with a real browser can still get through. Only the speed is limited then.
- The requests still reach the Mac through your home connection. When the connection itself is full, use **Emergency mode**. For your own domain at Cloudflare, the **Under Attack** mode in the Cloudflare dashboard stops them before they reach your home.

### Emergency mode
When **Under attack** is not enough, or all of your sites suffer, open **WAF > Summary**. The **Emergency mode** card closes all public addresses at once, in two steps. The `.lab` addresses and Tailscale stay open in both.

1. **Show the maintenance page**: visitors from the internet see an "under maintenance" page on every site. Outside services that call your sites, such as payment webhooks, are refused too.
2. **Cut off completely**: appears after the first step, for when the Mac still cannot keep up. All public addresses are cut off, so no request from the internet reaches the Mac. Visitors see an error from Cloudflare, and the GitHub webhook stops as well.

**Open again** brings everything back:

| Kind of address | After it was cut off and opened again |
|---|---|
| Permanent address | Back at the same address |
| Temporary address without a time limit | Open again with a new address |
| Temporary address with a time limit | Not opened again automatically. Open it on the **Public** tab of the site |

This lasts until you open everything again, also when the Mac restarts. While it is on, the Alerts bell reminds you.

### Protection history
The **History** tab records who was blocked automatically and who changed something: emergency mode, Under attack, Known bad addresses, sites that were opened or closed, WAF rules, and the block list. **Details** shows the requests that got an address blocked. It is kept for as long as the records of IP addresses under **Analytics**. The addresses of visitors are not sent out of this Mac.

### Testing the protection
On the **Per site** tab, press **Test**. This Mac sends one example of every attack to its own site, then shows which were refused, only logged, or got through. The examples are harmless, do not reach the app, and are left out of the statistics. When they are only logged, the button **Change to Block** is right there.

### What the WAF does not do
The rules under **Per site** only look at the page address and the browser name, and form contents are only checked at public addresses. The WAF stops bots and careless attacks; it does not replace a secure app.

## Activity log
The **Activity** menu records every action: who, what, when, and from which IP. Records are cryptographically linked so that silent changes or deletions can be detected.

### History storage
The panel's history **does not pile up without limit**: the panel trims it by itself about every two hours. The **History storage** card at the bottom of the Activity page shows the size of the panel database, plus the number of records, the oldest date, and the retention of each kind (audit trail, job history, system metrics, network metrics, connection quality, hardware readings).

- The **audit trail** is kept for 365 days and the **job history** for 90 days by default; both always keep the newest records (at least 1000 and 200 rows) so they never go empty. Network and hardware metrics stay at 7 days and cannot be changed.
- An admin can change the audit retention (**90 to 3650 days**; the lower limit protects the security trail) and the job history retention (**7 to 3650 days**). A corrupt or out-of-range value falls back to the default, never to a value that deletes more.
- A shorter retention only takes effect at the next trim. The **Delete now** option trims immediately and asks for typed confirmation because the deletion is permanent. Jobs that are running or queued are never deleted. A change needs re-verification and is recorded in Activity (`retention_set`).
- **Deleting job history** (admins only): the trash icon on each row deletes one entry with its output. **Delete failed** (failed, timed out, interrupted, or partly done) and **Delete all finished** delete in bulk after you type `delete`. Queued or running jobs cannot be deleted.
- **Trimming the audit log** (admins only): audit entries cannot be deleted one by one, because each entry is locked to the previous one with a hash. The trimming section under the Audit table drops every entry before a chosen date, always from the oldest end, so the hash chain can still be verified. The newest entry is always kept.
- Both ask for re-verification and are recorded in Activity.
- Application log files (nginx, databases, and so on) are managed separately by the daily `logrotate` outside the panel, not by this card. It only handles the logs of MacPanel and the services it manages; logs of other programs are left alone.

### Background jobs and history
Long actions (installing or removing a Docker app, installing PHP or a runtime, backups, updates, changing the database version, deploys) run in the background, not in a browser tab. Closing or reloading the page **does not cancel them**.

- **The Jobs button** in the top bar shows the number of queued or running jobs. Clicking it opens **Jobs and history** with the tabs **All, Running, Queued, Done, Failed, Timed out** and their counts (the Interrupted and Partly done statuses are included in the Failed tab). Click a row to open its details. The list contains the 50 most recent jobs plus all that are still active; **All activity** opens the full history with search.
- **The job tray** (bottom right corner) shows each queued or running job: the name in plain language, how long it has been running, and the latest output line (e.g. image layer download). After the page is reloaded or opened from another device, the tray reloads the jobs that are still running. Successful ones disappear on their own; failed ones stay visible until you close them.
- **Queued**: long jobs run one at a time. The second one has the status **Queued** (with an explanation) until the first finishes, then changes to **Running**. Quick actions, such as pausing a site, only wait 20 seconds. After that the panel answers that nothing was changed; try again when the job is done.
- **Activity > Jobs and history** is a table of all jobs: time, name, user, status, and duration. The **Details** button opens the full output, the time spent waiting in the queue, the exit code, and a copy button; for jobs that are still running, the output updates live. The shortcuts above the table filter by status.
- **Interrupted**: if the panel is restarted while a job is running (e.g. when the panel is updated), that job is cut off and marked Interrupted. Run the action again; installs are safe to repeat.
- Job output is redacted of passwords and tokens, and image download logs are condensed (one line per layer) so the history does not bloat.

## Security model in brief
- The panel only listens on loopback and is only exposed through nginx to the private network.
- The panel does not run as root and does not use a shell for its commands; it only calls fixed `macpanel` commands with validated arguments. Shell tasks in Workers and cron are the exception: they contain your own script.
- Features that need `sudo` ask for the Mac login password, use it once through stdin, and do not store it. After 5 wrong passwords within 10 minutes, attempts are refused for a while.
- The only MacPanel parts that run as root are the ones you install yourself: the port-blocking helper, the service that proxies all apps, and `dnsmasq` (for `.lab` DNS) once it is locked under **System > DNS**. `tailscaled` from Homebrew, and `dnsmasq` until it is locked, also run as root, although your account can change their files. The limits are described in `SECURITY.md`.
- A site that is opened to the internet runs isolated, unless you turn that off: if it is broken into, its code cannot read other files on this Mac. How it works and its limits are in the Website chapter, "Isolation of a site".
- There is no web terminal or file manager.
- Database passwords are never sent to the screen unless you request them through a verified action.

## Quick search

The **Search** box in the top bar opens a search for pages and tabs (e.g. "tailscale", "clean cache", "crontab"), sites, services, databases, tasks, and document titles. Shortcuts: `Ctrl K` (or `Cmd K` on a Mac) from anywhere, or `/` when you are not typing. Arrows select, Enter opens, Esc closes. Site and service data is loaded when the search is opened and cached briefly; admin-only pages do not appear for the read-only role.

## Language

The panel is available in Bahasa Indonesia and English. Choose the language from the profile menu (top right corner), the My profile page, or the login screen. The choice is saved to your account so it follows you to other devices; on the login screen it is only remembered in this browser.

The order of resolution: the account's choice, then the browser language, then Indonesian. The interface, this guide, dates and times, hardware/network/service-exposure alerts, the disk cleanup catalog, job titles, and error messages follow the chosen language. Job logs are translated line by line when shown; lines from other tools (brew, npm, Docker) appear as they are, and the copy button copies the original output. The language of phone messages is chosen separately in **Settings > Phone notifications**. Text that has no translation yet is shown in Indonesian.

How to add a language is described in `CONTRIBUTING.md` in the MacPanel repository.
