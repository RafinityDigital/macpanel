# Design and threat model

This document explains what MacPanel protects, from whom, and how. The code structure is in [architecture/README.md](architecture/README.md), and the rules for reporting a vulnerability are in [SECURITY.md](../SECURITY.md). This is a translation of [DESIGN.md](DESIGN.md); change both together.

## 1. Goals and limits

**Goal:** a web interface on top of the `macpanel` command, so that a Mac used as a development server can be managed the way aaPanel or cPanel manages a server.

**Deliberately missing:** a file manager, a web terminal, FTP, a mail server, and access to the panel from the public internet.

## 2. The parts

```
browser -> nginx panel.<tld> (mkcert TLS, tailnet only) -> panel (Go, 127.0.0.1:9100)
                                                              |- SQLite: accounts, sessions, audit, jobs, metrics
                                                              '- macpanel (Python): brew, nginx, launchd, mise, databases, docker
```

- The panel is a single Go binary, run by the LaunchAgent `com.macminiops.panel` as a normal user. The React UI is served as static files.
- The panel database is `~/.config/macminiops/panel/panel.db`. The key that encrypts TOTP secrets is in the macOS Keychain.
- The deploy webhook receiver is a separate listener on loopback (port 9101).
- The WAF and the statistics per site are nginx settings in `~/MacPanel/server/nginx/guard/`, loaded for every site. The panel reads the log of nginx; no visitor passes through the panel.
- The default domain suffix is `.lab`; it can be changed with `macpanel domain`.

## 3. Threat model

What is protected: the owner's macOS account, which means code, SSH keys, databases, and backups. A panel that can run commands means that **if the panel is broken into, that account is taken over too.** This risk cannot be removed, only narrowed.

| Threat | What is done about it |
|---|---|
| Someone on the home network reaches the panel | The panel is only on `127.0.0.1`; nginx only accepts the tailnet; the list of devices that may open the panel can be narrowed on the Security page |
| Guessing a password | argon2id, lockout on the server, TOTP (can be turned off per account), alerts for failed sign-ins and for sign-ins from a new device |
| Bypassing sign-in | Every route has an access level in one table; tests make sure that every route that is not public refuses a request without a session |
| Session theft and CSRF | `__Host-` cookie with `HttpOnly`, `Secure`, `SameSite=Strict`; a CSRF token per session; an `Origin` check; CSP `default-src 'self'` |
| Command injection | Fixed `macpanel` commands with list arguments, no shell; every parameter is validated; the process environment is cleaned |
| A session left open | Dangerous actions ask for the password again (valid for 15 minutes); deletions also ask for the target name to be retyped |
| A cloned repository reaches beyond its folder, or the owner's SSH key is used without asking | Only `https://` and `git@host:` addresses; private repositories use a key that belongs to the panel; the server's fingerprint is accepted once; hooks and submodules are off; a site whose files link outside the project is refused |
| A test copy sends real email or bills real customers, or is made by an outsider | A copy runs closed off from the internet and its keys of outside services are emptied; a push only updates a copy that exists, and pull requests and forks are ignored; the settings and config of a copy cannot be changed from the panel, so that it cannot leave its box; outgoing connections and the public address are for admins only |
| Secrets leaking through logs | Passwords only go through stdin or 0600 files; command output is filtered before it is stored |
| Covering tracks | A hash-chained audit trail; `panel audit verify` checks it |
| A leaked API token | Only its hash is stored, it expires, and there are three levels; sign-in, credentials, `.env`, and account management are never open to tokens |

**What remains:**
- Anyone who already controls the macOS account that owns the panel can change its database and audit trail. The hash chain detects changes, it does not prevent them.
- An admin with a full session can create Shell tasks. They hold a free-form script that runs as that account. This is a feature, guarded by asking for the password again and by logging.
- Installing packages, running deploys, and restoring sites run project code or third-party code as that account.
- Some parts have not had a security review. The list is in [SECURITY.md](../SECURITY.md).

## 4. Authentication

- There is no sign-up page on the web. The first account is created in Terminal with `panel user add`; an admin can add other accounts from the panel with a temporary password that must be changed.
- Passwords: argon2id (64 MB, 3 iterations, 2 lanes), at least 12 characters.
- TOTP RFC 6238, one step of tolerance. A step that was already used is refused. Ten recovery codes are stored as hashes and work once. The key is shown once, as a QR code and as text. The QR code is made on this Mac (`internal/qr`), so the key does not pass through an outside service.
- Sessions: a random 256-bit token stored as a hash; a session ends after 30 minutes without use (an admin can choose 15 minutes to 12 hours) or 12 hours after sign-in.
- Lockout within a 15-minute window: 5 wrong attempts per account from one IP address, 20 per account from all addresses, and 10 per IP address. The attempt is counted before the password is checked, so simultaneous requests are counted too. Trusted devices, 2FA codes (5 per account), and signed-in sessions have their own counts, so other people's guesses do not lock out the owner. Changing the password clears the lock.
- A trusted device skips TOTP for 30 days, at most 10 per account. Dangerous actions still ask for the password again.
- The `viewer` role can only read, and manage its own account.
- Roles that an admin makes (table `roles`, `internal/store/roles.go`) consist of rights. Their accounts reach only the sites and databases an admin picked. The routes open to each right are in one list (`internal/core/operator.go`); a route that is not on it is refused, so a new route starts closed, and a new right starts turned off. A role that is missing, disabled or unreadable means that the account cannot sign in. In the database these accounts are still written as `operator`, so that an older version of the panel keeps limiting them. They have no API tokens and see only the jobs they started, plus webhook updates of the test copies of their sites. Access to a test copy always comes from the site it was made from. This limits the panel, not the Mac: a deploy runs project code as the owner's account, so whoever can change that code can read other files of the account.

## 5. Running commands

Handlers run `macpanel` through `internal/core/runner.go`: a fixed binary, list arguments, a cleaned environment, a time limit that stops the whole process group, and output limited to 256 KB. The only domain package that calls programs directly is the metrics collector in `internal/system`, without any user input.

Actions that change something are recorded in the job history and the audit trail. Long actions run in the background, one at a time; one that is cut off because the panel restarts is marked as interrupted.

## 6. What uses root

The panel and `macpanel` run as a normal user. Root is used in two ways.

**One-time `sudo` steps.** Some actions ask for the Mac login password: the local domain, encrypted DNS, locking the dnsmasq files and going back, installing and removing WARP, installing the firewall helper, and setting up and removing the All apps coverage. The password goes through stdin to one fixed `macpanel` command, is not stored, and is masked in the output. All of these features share one limit: 5 wrong passwords within 10 minutes.

**Small root services the owner installs.**

| Service | What it accepts from the normal account | Its limits |
|---|---|---|
| Firewall helper (`com.macminiops.fw-helper`, `cmd/fwhelper`) | Four operations over a Unix socket: status, set one port, confirm, and uninstall (opens every blocked port) | Only the account that installed it; port 22 cannot be blocked; important ports cannot be blocked entirely; a change can revert by itself |
| pf rule loader (`com.macminiops.pf-block`) | Nothing; it reads a root-owned list of ports | Only loads block rules, at boot and when the list changes |
| All apps (`com.macminiops.tun`, `/Library/MacPanelTun`) | One short request file: an action, a port number, and the IP addresses of the VPN server | The content must match a fixed pattern; `mihomo` runs from a root-owned copy pinned by its SHA-256 fingerprint; VPN accounts and passwords are never sent |
| dnsmasq, once locked (`com.macminiops.dnsmasq`, `/Library/MacPanelDNS`) | Nothing; `macpanel` changes its configuration only through a root-owned script, after the Mac password | At most two suffixes, two addresses and two upstream servers, each matching a fixed pattern; options that run a program or write a file cannot be expressed; the program is a root-owned copy that only loads macOS libraries; a change that stops the answers is taken back |

All apps mode always starts as a trial that ends by itself. The root service enforces the time limit, so the network comes back even if the panel or the browser is dead. Other programs in the same account can also send requests to the firewall helper and to this service, so neither protects against malware that already runs in that account.

Encrypted DNS adds no root service of MacPanel's own: `dnscrypt-proxy` runs as a normal user behind dnsmasq. Cloudflare WARP brings its own system service.

**`tailscaled` from Homebrew, and `dnsmasq` until it is locked,** also run as root, through `sudo brew services`. The Homebrew folder and the dnsmasq configuration in it belong to the normal account, so any program in that account can change what root runs at the next start. Neither is a boundary against malware. dnsmasq keeps starting as root after locking, because port 53 on a single address needs it; it drops to `nobody` right after.

## 7. nginx configuration

- Settings made in a form produce a configuration from a model. The raw editor and the form output go through the same policy check (`internal/sites/nginxconf.go`): only allowed directives, every server block must limit access to the tailnet, `root` must be under `wwwroot`, file paths must not leave it through `..` or through variables that visitors control, and `proxy_pass` only goes to `127.0.0.1`.
- Saving: back up the old version, write atomically, `nginx -t`, reload. A failure at any step restores the old version.
- Its limit: the policy check has its own parser, so in rare cases it can read a file differently from nginx. `nginx -t` only checks syntax.
- Temporary public access uses a separate loopback listener per site, always has a time limit, and refuses system sites.

- The WAF works with patterns on the page address and the browser name, a list of IP addresses, and rate limits. It logs until an admin switches a site to blocking; the block list applies in every mode. The panel's own site is left out, and the address of the device in use cannot be blocked, so that nobody locks themselves out.
- What is sent in forms is checked at public addresses by a process of its own (`panel inspect`), because it parses what strangers send. The panel only reads its record through `macpanel waf body`: the page, the name of the field and the numbers of the rules, never the contents. When that process is down, the site stays open and the owner is told.
- Under attack: at public addresses nginx only passes on browsers that carry a signed pass. The process `panel inspect` gives it out after the browser did a small calculation, and it is tied to the site, the IP address and the time. nginx checks it by itself and also ends the mode by itself, so a panel that is down does not close the site. When the process is down, the site stays open with only a limit on the speed.
- Known bad addresses are downloaded as data, never executed, and compared in nginx. The addresses of visitors are not sent to the sources.
- What is found in forms counts for the automatic blocking. The pattern tells an attacker from somebody who writes an article: attack tools keep trying something else in short input, while a writer repeats the same findings in long texts. So what counts is a request with a new kind of finding in input of up to 100 characters: 10 such requests in 90 seconds are enough to block. What ordinary visitors send there on several days does not count. That "ordinary" mark only changes the count, it never opens anything.

## 8. Docker

A Compose file is checked against an allow list before it runs: unknown options are refused. Among those refused are `privileged`, host networking, `cap_add`, `devices`, `provider`, files and mounts outside `wwwroot`, `docker.sock`, and ports that are not bound to `127.0.0.1`. Catalog apps may only use their own folder, volumes, and networks. Only `wwwroot` is shared with the Colima VM. Apps from an extra catalog source are marked as unverified and need approval.

## 9. Backups and secrets

TOTP keys, webhook secrets, the ntfy topic and the token of the Telegram bot are stored encrypted in the panel database (AES-GCM, with a key from the macOS Keychain). They are never shown again after they are saved.

`.env` files, database credentials, and proxy connections only go into a backup inside an archive encrypted with `age`. Without a public key that part is skipped. SSH private keys, the TOTP key, and the certificate CA are not included. Restoring does not overwrite what already exists, and a private key pasted into the panel is only used during the restore.

## 10. Forms

This holds for every form in the panel, including those in dialogs and settings cards. The code is in one place, `ui/src/features/ui/form.tsx`, and is used through `ui/src/ui.tsx`. `ui/src/fields.guard.test.ts` scans the code of the pages and fails when a form goes another way; the exceptions are listed in that file with their reasons.

- **The label** is above the field and always visible. A field that may be empty ends its label with "(optional)", or its hint says what empty means. An example goes in the placeholder and never replaces the label or the hint.
- **The hint** is one line below the field. A required field that is still empty starts it with "Required.", without red.
- **A field with a wrong value** gets a red border, and the reason is shown in red in the place of the hint, not below it. The reason says what to enter. Screen readers get the same through `aria-invalid` and `aria-describedby`. The built-in messages of the browser are not used, because they come in the language of the browser.
- **When it turns red:** at once, when typing on cannot make it right. When it still can (a code that is not complete, an address that is not finished), after the field is left or the form is sent. An empty field is never red.
- **An answer of the server** about one field is shown at that field and goes away as soon as its value changes. Any other answer is shown in a box above the buttons, or in the note of the card. The match is made on the translation key, not on the sentence.
- **The rules for a value** in the panel are those of the server and never stricter. The server still checks everything itself.
- **The main button** is disabled while something is missing, and the reason is written near it: "Still needed: name, a valid port.", "No changes yet.", or another sentence that explains it. In a form of one field with the button beside it, and when signing in or typing the password again, the line below the field is the reason. A button that is disabled because it is at work gives no reason; its text has already changed, for example to "Saving…".
- **Order of the buttons:** Cancel, then the main button, at the bottom right. In a card with its buttons on the left the main button comes first.
- **Spacing and sizes:** 4 px between label, field and hint; 16 px between fields; 24 px at the edge of cards and dialogs (16 px on a phone). Fields and buttons are 36 px high, 44 px on phones and touch screens. Dialogs are 520 px wide, or 760 px for a form with two columns or wide content.
- **Nothing moves.** The line below a field is as high as its longest hint, also while another text is shown. When the reason is longer than the hint, `room` keeps the space for it. Only a long answer of the server can add a line.
- **Keyboard:** a dialog puts the focus in its first field (`data-autofocus`), or on its first control. Enter sends the form; when something is missing, nothing is sent and the focus goes to the first field that has to be filled in or corrected. An answer of the server about one field moves the focus there as well. In the confirmation dialog that asks to type a word again (`ConfirmDialog`), Enter does not start anything. Esc closes the dialog, and the focus returns to the button that opened it.

Other ways are only for search boxes and filters (any text is fine), rows inside a table (the red border is in the cell, the reason near the button), and editors of a whole file (the answer of its check has many lines).
