# Proxy and Cloudflare WARP

The **System, Proxy** tab sets how apps on the Mac reach the internet: directly, or through the connection you choose (a Trojan/VLESS-style account or subscription, your own VPS, Tor, Cloudflare WARP, or a custom proxy). The sites you visit then see that connection's IP instead of your home IP. This is **not anonymity**: whoever runs that connection can still see the traffic.

## Cards in the panel

- **Status**: "Going out through: ..." or "Direct, no proxy", the last measured exit IP (masked), one **macOS system proxy** switch, and **Check IP**.
- **Connections**: every connection you have. One is chosen. Each connection's buttons, test results and settings are under **Details**.
- **Protection**: encrypted DNS.

### macOS system proxy

This switch points apps that follow the macOS proxy settings (generally Chrome, Safari, and other Chromium browsers) at the chosen connection. **Off by default.** Local addresses, the home network, the tailnet, and `.lab` domains are excluded (bypassed) so the panel and local sites stay reachable. Your previous proxy settings (including an office proxy) are saved and restored exactly when you turn it off.

The switch is locked while no connection is chosen, or while the chosen connection is not connected.

### Check IP

Compares the IP that outside sites see without the proxy and through the chosen connection. Addresses are partially masked. For WARP the result is "hidden" only if the IPs differ and WARP is actually active. You can run it before turning the system proxy on; while the switch is off, apps still go out directly.

### Who follows the system proxy

The system proxy applies only to web traffic (TCP) from apps that choose to follow it. Command-line tools (`curl`, `git`, `brew`, `npm`), Go/Node programs, apps with their own proxy settings (including Firefox), and UDP traffic (WebRTC, RustDesk) do **not** follow it. Because WebRTC does not follow it, sites such as whoer.net may still show your real IP.

## Connections: account or subscription, your own VPS, Tor, WARP, custom proxy

Each connection provides just one local port on `127.0.0.1`. Add one with **Add connection**.

| Connection | Cost | Notes |
|---|---|---|
| Account or subscription | From your provider | Trojan, VLESS (including Reality), VMess, Shadowsocks, Hysteria2. Paste links, a subscription URL or Clash YAML. Uses `mihomo` from Homebrew. |
| Your own VPS | Whatever you have | The Mac connects to the VPS over SSH (`ssh -D`); traffic exits with the VPS IP. No third party. |
| Tor | Free | Installed through Homebrew. Slow, the IP changes, many sites block Tor exits, and security scans through Tor can be detected as attacks. It is "ready" only after bootstrap reaches 100%. |
| Cloudflare WARP | Free | Cloudflare's app, installed on the Mac. Listed only when it is installed. |
| Custom proxy | From you | HTTP, HTTPS, or SOCKS5, optionally with a login. |

Free public proxies are deliberately not provided: their operators can see your traffic, and many are set up to snoop on or inject content.

- **Choosing:** press **Choose** on a connection that is already connected. A system proxy that is on is redirected to the new connection right away.
- **Chosen and In use:** **Chosen** means the connection will be used once the system proxy is turned on. **In use** means the system proxy is on and going through it.
- **Test:** exits through that connection and compares with the direct IP (masked). For Tor it is also verified through `check.torproject.org`. If the result is "same", that connection does not change the visible IP.
- **Custom proxy with a login:** the login is stored in a file with permission 600 and used by a local forwarder (`gost`, installed through Homebrew). The login does not appear in process arguments, in the registry, in the status sent to the panel, or in Docker containers.
- All the panel can prove is the connection's exit IP; it cannot inspect the content of app traffic.

### Removing a connection

Every connection can be removed from its **Details**, including the chosen one.

- While the system proxy is going through that connection, removal is **refused**, because apps would suddenly go out with your home IP. The dialog offers to turn the system proxy off first.
- After the chosen connection is removed, **no** connection is chosen. The panel does not pick another one for you.
- A VPS added with the guide: the key the panel created is deleted from the Mac, and the dialog shows the command that removes the account on the VPS.
- A VPS filled in manually: the key file and its line in `authorized_keys` on the VPS are **not** removed. Delete them yourself if you no longer need them.
- Account or subscription: its accounts, passwords and subscription URL are deleted from the Mac as well and cannot be restored.
- WARP: removing it uninstalls the Cloudflare app from the Mac; see "Installing and removing WARP" below.

## Account or subscription (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Choose **Add connection**, type **Account or subscription**, then paste one of these:

- **Account links**, one per line: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` or `hy2://`.
- **One subscription URL.** The answer may be Clash YAML, a list of links, or a base64 list of links.
- **Clash YAML**, the whole file or just the `proxies:` part.

The panel saves it, starts it and tests the servers. One paste becomes **one connection**, however many servers it has. If the `mihomo` package is missing, the connection is still saved and **Details** offers to install it.

**Choosing a server.** **Details** lists the servers with their type, masked address and delay. **Automatic** uses the fastest one and moves on by itself if it dies; **Choose** locks one server. **Test all delays** measures again. Changing the server only drops connections going through this connection.

**Subscriptions.** **Update subscription** downloads the latest list; the panel does not update it by itself. The old list stays in use if the download fails or comes back empty. Traffic and expiry are shown when the provider sends them.

**Certificates.** Server certificates are always checked. If an account asks for the opposite (`allowInsecure`, `skip-cert-verify`), the panel stops and asks first. For a server with a self-signed certificate, include its fingerprint (SHA-256, 64 hexadecimal digits): `fingerprint` in YAML, `pcs=` in Trojan/VLESS links, or `pinSHA256=` in Hysteria2 links. With a fingerprint, only that certificate is accepted.

**Only the server list is taken from a subscription**, with known fields. Rules, DNS, TUN, scripts and other settings are ignored. Servers pointing at this Mac are refused; private network or tailnet addresses are only accepted from accounts you paste yourself. Subscriptions must use https unless you agree to http. The limits are 600 servers and 5 MB.

**Secrets.** Accounts and subscription URLs are stored in files with permission 600, are not shown again, and do not appear in process arguments, logs or the activity record. The panel only shows the server name, type and masked address.

**If it cannot connect**, the reason is shown on the connection. Some protocols do not say that the password is wrong: the server just drops the connection, and the panel reports exactly that.

The account provider can see which sites you visit. Only web traffic (TCP) goes through; UDP does not.

## Adding your own VPS

Choose **Add connection**, type **My own VPS**, **Guided**:

1. **Address.** Enter a name, the host and the SSH port. The panel creates a dedicated key in `~/.ssh/macpanel_proxy_<name>`; an existing file is never overwritten.
2. **Command.** Copy the single command shown and paste it into the VPS terminal (bash or zsh). It downloads nothing and is safe to run again.
3. **Result.** Paste the line starting with `MACPANEL-PROXY` into the panel. The panel scans the VPS host key itself; if the fingerprint differs, nothing is saved. If it matches, the connection is saved, started and tested.

An unfinished setup stays on the Connections card with **Continue** and **Cancel setup** buttons. If you already ran the command on the VPS, copy the undo command from the cancel dialog before you confirm; the panel no longer keeps it afterwards.

**Fill in manually** is still there for an account and key you prepared yourself. The private key must be in `~/.ssh` with permission 600 and no passphrase; only `ssh` and `ssh-keygen` read it.

The VPS host key is **pinned**: the panel rejects a VPS whose fingerprint differs, and `ssh` runs with `StrictHostKeyChecking=yes` and a dedicated `known_hosts` file.

**Protection on the VPS.** The command creates the account `macpanel-proxy` (no sudo, password or shell) and a separate nftables table that only applies to that account: loopback, the addresses of the VPS itself, private networks, the tailnet and cloud metadata are refused; DNS to the VPS resolvers is allowed. Other firewall rules and `sshd_config` are not changed; if `AllowUsers` or another sshd setting is in the way, you are only told. Without nftables, systemd or an ED25519 host key, the command stops before changing anything. The undo command is in the guide and in the remove dialog. Not limited: the public IP of a VPS behind NAT when the host you entered is not that public IP, and Unix sockets on the VPS for someone who holds the key file.

**Status.** Exit IP, country, latency and "VPS internal access" are only measured after connecting or when you press **Test**. A disconnect reads "before ..." if nothing was watching at the time. When a connection fails, the reason is shown on it.

## Cloudflare WARP

WARP's mode, proxy address, connect, disconnect and remove are under **Details** on the Cloudflare WARP row. The Cloudflare IP is shared and often recognized as WARP.

### Why Proxy mode

WARP has two ways of working. **Full tunnel** mode takes over the routes and DNS of the entire computer. If the computer also uses Tailscale, the two collide: Tailscale loses UDP and goes offline, so remote access (including RustDesk over the Tailscale address) is cut as well. **Proxy** mode only creates a tunnel for apps that are pointed at a local SOCKS5 proxy, without touching system routes or DNS, so Tailscale stays normal.

For that reason the panel and `lab` **refuse** full tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`). Allowed modes: `proxy` (recommended), `doh`, `dot` (the last two are DNS only; your IP is not hidden).

### Installing and removing WARP

If WARP is not installed, choose **Add connection**, type **Cloudflare WARP**. The panel downloads Cloudflare's official package through Homebrew (checksum verified), checks that its signature is from Cloudflare, installs it with the macOS installer, registers, and sets **Proxy** mode. WARP is deliberately **not connected** yet: a fresh install defaults to full tunnel, which cuts Tailscale, so Proxy mode is set first and connecting is a separate step.

- Installation needs your Mac login password **once**. The panel passes it through stdin to one fixed command, does not store or log it, masks it from output, and limits wrong attempts (5 per 10 minutes, shared with the firewall helper).
- macOS may ask for approval of a network extension in System Settings. You must approve that yourself on screen; the panel cannot do it.
- **Remove** (retype `warp`) disconnects WARP, deletes the registration, then uninstalls the app through Cloudflare's official uninstaller. It is refused while the system proxy is going through WARP. A new registration is created if it is installed again.

## Automatic guard

A system proxy pointing at a dead connection cuts the internet in the apps that follow it. For that reason, while the system proxy is on, a small LaunchAgent checks the chosen connection every few seconds, whatever its type. Hiccups of a few seconds are ignored; the guard only acts when the connection has not served for **45 seconds in a row**: the system proxy is turned off and the previous settings are restored, so apps go out directly with your home IP.

For an account or subscription, "serving" means the server in use answers a small test through that connection, not just that its local port is open. In Automatic mode other servers are tried first.

The guard keeps running, and once the connection has served steadily for **30 seconds** the system proxy is turned back on automatically (for up to 12 hours; after that, turn it on yourself from the Status card). The automatic restore is cancelled if you turn the system proxy off yourself, disconnect WARP while WARP is the chosen connection, or remove the chosen connection.

While the guard has the proxy off, a warning shows in the alert bell on every page. After it comes back, the Status card shows how long it was off for 6 hours. Apps that were open while the proxy was off, browsers above all, may keep using direct connections: close and reopen them. Events are written to `~/Library/Logs/macminiops-warp-guard.log` (events only, no routine lines).

## Encrypted DNS

Hiding the IP is not enough if DNS still leaks. Ordinary DNS (port 53) is unencrypted, and some network operators **intercept it and redirect it to their own resolver**, even when the computer asks `1.1.1.1`. As a result, checker sites may show the ISP's resolver even though your web IP has changed. WARP's `proxy` mode, for example, resolves site names through the system resolver, so those names get intercepted too.

The **Encrypted DNS** part of the Protection card sets up a local chain: the macOS resolver, then dnsmasq, then `dnscrypt-proxy`, which speaks DNS-over-HTTPS to the provider of your choice (Cloudflare, Quad9, or Google). DoH cannot be redirected the way ordinary DNS can.

- **Turning on:** press **Turn on encrypted DNS**, choose a provider, then type your Mac login password. The password is used once for a single `sudo` step (restarting dnsmasq) and is not stored. The panel installs `dnscrypt-proxy` through Homebrew if it is not there yet.
- **Safe against misconfiguration:** system DNS is only changed after the chain is proven to answer and `*.lab` names still resolve. If any stage fails, everything is rolled back and system DNS is not touched.
- **Guard and fallback:** dnsmasq tries DoH first and only falls back to the same provider's ordinary DNS if DoH does not answer (e.g. after a reboot, before login, while the DoH agent is not running yet), so the internet and Tailscale do not drop. If the whole chain is down, system DNS is restored automatically to its original value within seconds. While the fallback path is in use, DNS is unencrypted and the card shows "On, not answering".
- **Turning off:** one button, no password. The DNS of each network service is restored exactly as it was (including "automatic").
- **Interception test:** compares the resolver that outside sites see through ordinary DNS and through DoH. If they differ, your DNS is being intercepted. If either path does not answer, the result is "cannot conclude yet", not a guess.

Limits to be aware of: the operator can still see that you are using encrypted DNS, only the names are unreadable; the DoH provider you choose can see the names you look up; and an existing dnsmasq now also forwards non-`.lab` names to DoH for devices that use it as DNS over the tailnet. Test sites may show the old resolver for a while because of caching.

## Docker apps (from the terminal)

Docker containers do not follow the system proxy. The Proxy tab no longer has a card for this; if an app is still routed through the panel's proxy, the tab shows a notice with a button to turn that off. Everything else is done with `lab warp app status | on | off`, which uses the chosen connection.

- **Catalog apps that support a proxy** (currently ScopeWeaver): `lab` writes the address `socks5://host.docker.internal:<port>` into the app's settings and restarts its container. A proxy you set yourself is saved and restored exactly when you turn this off.
- **Other Docker Compose projects:** your compose file is **not modified**. `lab` creates an extra file at `~/.config/macminiops/warp-compose/<proyek>.yaml` with the proxy variables and recreates the running services. Data in volumes is safe; data that exists only inside the container is lost. Turning it off deletes that file and recreates the services from the original file. Projects outside your home folder, or behind a symlink, are rejected.
- Turning it on only works if the chosen connection is serving and **reachable from inside the container**; `lab` tests this first.
- After you choose another connection, apps that are already on keep using the old one; turn them off and on again.
- All that is proven is that the setting is in place and the proxy is reachable. Some apps ignore proxy variables.

## From the terminal

```
lab warp sysproxy on | off | status     # system proxy through the chosen connection
lab warp ip                             # direct IP vs through the chosen connection (masked)
lab egress status                       # all connections; active: null = none chosen
lab egress add tor | ssh | custom ...   # register a connection (not started yet)
lab egress add proxy --id <name> < account.yaml              # accounts, subscription URL or Clash YAML from stdin
    [--tls ask|verify|insecure] [--allow-http]               # default ask: stop if an account wants its certificate unchecked
lab egress start | stop | remove | use | test <connection>
lab egress servers | delay | refresh <connection>            # list servers, test all delays, update the subscription
lab egress pick <connection> <key|server name|auto>
lab egress install-tool tor | custom | proxy   # install tor, gost or mihomo through Homebrew
lab egress vps prepare <name> --host <host> [--ssh-port N]   # create the dedicated key
lab egress vps script <name> [--undo] [--lang id|en]         # command for the VPS
lab egress vps finish <name> '<result line>'                 # verify, save, start, test
lab egress vps cancel <name>                                 # cancel the setup
lab warp status                         # combined status (JSON)
lab warp connect | disconnect
lab warp mode proxy                     # proxy | doh | dot; full tunnel modes are refused
lab warp install | uninstall [--password-stdin] [--dry-run]
lab warp app status                     # Docker apps that support a proxy
lab warp app on | off <app|compose-project>
lab doh status | on | off | test
```
