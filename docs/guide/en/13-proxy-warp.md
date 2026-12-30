# Proxy and Cloudflare WARP

The **System > Proxy** tab sets how apps on the Mac reach the internet: directly, or through the connection you choose (a Trojan/VLESS-style account or subscription, Tor, Cloudflare WARP, or a custom proxy). The sites you visit then see that connection's IP. This is **not anonymity**: whoever runs that connection can still see the traffic.

## Cards in the panel

- **Status**: "Going out through: ..." or "Direct, no proxy", the last measured exit IP (masked; results older than 15 minutes are not shown), one **Proxy** switch, a choice of which apps are covered, and **Check IP**.
- **Connections**: every connection you have. One is chosen. Each connection's buttons, test results and settings are under **Details**.
- **Protection**: strict mode and WebRTC in the browser, plus one line with the state of encrypted DNS and a link to the DNS tab.

### Two coverages: some apps or all apps

Below the switch there is one choice, **Apps that go through the proxy**. Choosing alone changes nothing yet.

| | Apps that follow the macOS proxy | All apps |
|---|---|---|
| Covered | Usually Chrome, Safari and Mac apps | Also terminal tools, Go/Node, and apps with their own settings |
| Not covered | Terminal tools, UDP, video calls | Tailscale, the home network, `.lab` sites (direct on purpose) |
| UDP to the internet | Stays direct | Goes through the connection when it is proven to carry it, otherwise closed |
| Setup | None | Once, with the Mac login password |

Only one coverage applies. When **All apps** is on, it decides. Turning the **Proxy** switch off turns both off. See "All apps" below.

### macOS system proxy

With the first coverage, the switch points apps that follow the macOS proxy settings (generally Chrome, Safari, and other Chromium browsers) at the chosen connection. **Off by default.** Local addresses, the home network, Tailscale, and `.lab` domains are excluded (bypassed) so the panel and local sites stay reachable. Your previous proxy settings (including an office proxy) are saved and restored exactly when you turn it off.

The switch is locked while no connection is chosen, or while the chosen connection is not connected.

### Check IP

Compares the IP that outside sites see without the proxy and through the chosen connection. Addresses are partially masked. For WARP the result is "changes your IP" only if the IPs differ and WARP is actually active. **The IP without a proxy is not necessarily your home IP**: if the router uses its own VPN, that is what gets measured. You can run it before turning the system proxy on; while the switch is off, apps still go out directly.

### Who follows the system proxy

The system proxy applies only to web traffic (TCP) from apps that choose to follow it. Command-line tools (`curl`, `git`, `brew`, `npm`), Go/Node programs, apps with their own proxy settings (for example Firefox when its proxy is set inside Firefox), and UDP traffic (WebRTC, games, remote desktop) do **not** follow it. Because WebRTC does not follow it, sites such as whoer.net may still show the IP you have without a proxy; see "WebRTC in the browser" below.

## Connections: account or subscription, Tor, WARP, custom proxy

Each connection provides just one local port on `127.0.0.1`. Add one with **Add connection**.

| Connection | Cost | Notes |
|---|---|---|
| Account or subscription | From your provider | Trojan, VLESS (including Reality), VMess, Shadowsocks, Hysteria2. Paste links, a subscription URL or Clash YAML. Uses `mihomo` from Homebrew. |
| Tor | Free | Installed through Homebrew. Slow, the IP changes, many sites block Tor exits, and security scans through Tor can be detected as attacks. It is "ready" only after bootstrap reaches 100%. |
| Cloudflare WARP | Free | Cloudflare's app, installed on the Mac. Listed only when it is installed. |
| Custom proxy | From you | HTTP, HTTPS, or SOCKS5, optionally with a login. |

Free public proxies are deliberately not provided: their operators can see your traffic, and many are set up to snoop on or inject content.

- **Choosing:** press **Choose** on a connection that is already connected. While the proxy is on, the new connection is tested first. If it does not reach the internet, the old one stays in use. A connection that is in use cannot be stopped or removed.
- **One state per connection:** **Ready** means connected and available to choose. **Chosen** means it will be used once the system proxy is turned on. **In use** means traffic is really going through it right now. **IP unchanged** means its exit IP is the same as without a proxy, so the connection does not change your IP; Status says so too. One cause can be a VPN on the router that exits through the same server. The panel only knows that the two IPs are equal, not why. The comparison uses full addresses on the Mac; only part of them is shown.
- **Test:** exits through that connection and compares with the direct IP (masked). For Tor it is also verified through `check.torproject.org`. If the result is "same", that connection does not change the visible IP.
- **Custom proxy with a login:** the login is stored in a file with permission 600 and used by a local forwarder (`gost`, installed through Homebrew). The login does not appear in process arguments, in the registry, in the status sent to the panel, or in Docker containers.
- All the panel can prove is the connection's exit IP; it cannot inspect the content of app traffic.

### Names and changes

When you add a connection, **Name** is filled from the account you pasted. If it is empty, the panel uses the subscription's name, or the type and masked address. The name is only for display: the id, port and chosen connection do not change when you rename it.

**Edit** under **Details** changes the name or the settings:

- **Accounts or subscription:** paste a new link, subscription URL or YAML. The field is always empty because what is stored is never sent to the browser; leave it empty to keep it.
- **Custom proxy:** scheme, address, port and login. If you change the address, the login must be entered again or removed, so the old login is never sent to a new address.
- **Tor:** name only. WARP cannot be renamed.

New settings are **tested first** while the old ones keep running. If they do not answer, nothing changes. The system proxy is not turned off during this, so apps do not go out without a proxy.

### Removing a connection

Every connection can be removed from its **Details**, including the chosen one.

- While the proxy is going through that connection, removal is **refused**, because apps would suddenly go out without a proxy. The dialog offers to turn the proxy off first.
- After the chosen connection is removed, **no** connection is chosen. The panel does not pick another one for you.
- A **VPS over SSH** from an older version is shown as "No longer supported". It is never started and can only be removed; its old LaunchAgent is removed with it. Keys in `~/.ssh` and the account on the VPS are not touched.
- Account or subscription: its accounts, passwords and subscription URL are deleted from the Mac as well and cannot be restored.
- WARP: removing it uninstalls the Cloudflare app from the Mac; see "Installing and removing WARP" below.

## Account or subscription (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Choose **Add connection**, type **Accounts or subscription**, then paste one of these:

- **Account links**, one per line: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` or `hy2://`.
- **One subscription URL.** The answer may be Clash YAML, a list of links, or a base64 list of links.
- **Clash YAML**, the whole file or just the `proxies:` part.

The panel saves it, starts it and tests the servers. One paste becomes **one connection**, however many servers it has. If the `mihomo` package is missing, the connection is still saved and **Details** offers to install it.

**Servers inside a connection.** One connection can hold several servers, and only one is used at a time. A connection with one server just shows its name, type, masked address and delay. With several, **Details** shows "Servers in this connection":

- **Automatic** uses the fastest one and moves on by itself if that server dies.
- **Use this server** locks one server (**Manual**). The panel does not move on by itself; **Back to automatic** undoes it. Changing the server only drops connections going through this connection.
- **Test delay of all servers** measures again. Search and type filters appear when there are more than 10 servers.
- Servers can be renamed. In a pasted account, servers can also be added (saved only if they answer) or removed. The provider manages the server list of a subscription, so only names can be changed there.

**Subscriptions.** **Update subscription** downloads the latest list; the panel does not update it by itself. The old list stays in use if the download fails or comes back empty. Traffic and expiry are shown when the provider sends them.

**Certificates.** Server certificates are always checked. If an account asks for the opposite (`allowInsecure`, `skip-cert-verify`), the panel stops and asks first. For a server with a self-signed certificate, include its fingerprint (SHA-256, 64 hexadecimal digits): `fingerprint` in YAML, `pcs=` in Trojan/VLESS links, or `pinSHA256=` in Hysteria2 links. With a fingerprint, only that certificate is accepted.

**Only the server list is taken from a subscription**, with known fields. Rules, DNS, TUN, scripts and other settings are ignored. Servers pointing at this Mac are refused; private network or Tailscale addresses are only accepted from accounts you paste yourself. Subscriptions must use https unless you agree to http. The limits are 600 servers and 5 MB.

**Secrets.** Accounts and subscription URLs are stored in files with permission 600, are not shown again, and do not appear in process arguments, logs or the activity record. The panel only shows the server name, type and masked address.

**If it cannot connect**, the reason is shown on the connection. Some protocols do not say that the password is wrong: the server just drops the connection, and the panel reports exactly that. A failed test older than 30 seconds is repeated by itself when the status is read, so one brief hiccup (for example right after the Mac restarts) does not stick.

The account provider can see which sites you visit. With the system proxy only web traffic (TCP) goes through; UDP is included in the **All apps** coverage when the server carries it.

## Cloudflare WARP

WARP's mode, proxy address, connect, disconnect and remove are under **Details** on the Cloudflare WARP row. The Cloudflare IP is shared and often recognized as WARP.

### WARP mode

WARP has two ways of working. **Full tunnel** mode takes over the routes and DNS of the entire computer. If the computer also uses Tailscale, the two collide: Tailscale loses UDP and goes offline, so remote access over the Tailscale address is cut as well. **Proxy** mode only creates a tunnel for apps that are pointed at a local SOCKS5 proxy, without touching system routes or DNS, so Tailscale stays normal.

| Mode in Details | What goes through WARP | How to turn it on |
| --- | --- | --- |
| Full | TCP and UDP, all apps | **Open All apps**, then turn it on in the Status card |
| Proxy | TCP only, apps that follow the proxy | **Apply mode** |
| DNS only (DoH, DoT) | DNS queries only, your IP is not hidden | **Apply mode** |

`macpanel warp mode` only accepts `proxy`, `doh`, and `dot`; full tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) are **refused** there. If Full mode is turned on directly from the WARP app, the Status card says that all apps go through WARP, the **Proxy** switch stays off, and Strict mode does not guard it. Only the **All apps** coverage uses the full tunnel: it excludes the Tailscale servers first and restores the mode by itself.

### Installing and removing WARP

If WARP is not installed, choose **Add connection**, type **Cloudflare WARP**. The panel downloads Cloudflare's official package through Homebrew (checksum verified), checks that its signature is from Cloudflare, installs it with the macOS installer, registers, and sets **Proxy** mode. WARP is deliberately **not connected** yet: a fresh install defaults to full tunnel, which cuts Tailscale, so Proxy mode is set first and connecting is a separate step.

- Installation needs your Mac login password **once**. The panel passes it through stdin to one fixed command, does not store or log it, masks it from output, and limits wrong attempts (5 per 10 minutes, shared with the firewall helper).
- Installing WARP registers this Mac with Cloudflare and means you accept its terms of service (`https://www.cloudflare.com/application/terms/`). The same goes for `macpanel warp install`.
- macOS may ask for approval of a network extension in System Settings. You must approve that yourself on screen; the panel cannot do it.
- **Remove** (retype `warp`) disconnects WARP, deletes the registration, then uninstalls the app through Cloudflare's official uninstaller. It is refused while the system proxy is going through WARP. A new registration is created if it is installed again.
- An installation that stopped halfway, for example because the registration failed, is resumed with **Finish installing** under **Details** on the Cloudflare WARP row, or `macpanel warp install` in Terminal. The package is not downloaded again.

## Automatic guard

A system proxy pointing at a dead connection cuts the internet in the apps that follow it. For that reason, while the system proxy is on, a small LaunchAgent checks the chosen connection every few seconds, whatever its type. Hiccups of a few seconds are ignored; the guard only acts when the connection has not served for **45 seconds in a row**: the system proxy is turned off and the previous settings are restored, so apps go out without a proxy. If you do not want that, turn on **Strict mode**.

For an account or subscription, "serving" means the server in use answers a small test through that connection, not just that its local port is open. In Automatic mode other servers are tried first.

The guard keeps running, and once the connection has served steadily for **30 seconds** the system proxy is turned back on automatically (for up to 12 hours; after that, turn it on yourself from the Status card). The automatic restore is canceled if you turn the system proxy off yourself, disconnect WARP while WARP is the chosen connection, or remove the chosen connection.

**All apps** over WARP does not use the system proxy, because WARP's full tunnel has no proxy port. When you move there, the system proxy is turned off without an alert.

While the guard has the proxy off, a warning shows in the alert bell on every page, unless **All apps** is on. For 6 hours after it comes back, the Status card says from when to when the proxy was off. Apps that were open while the proxy was off, browsers above all, may keep using direct connections: close and reopen them. Events are written to `~/Library/Logs/macminiops-warp-guard.log` (events only, no routine lines).

## Strict mode

Off by default. While it is on, the guard does **not** turn off the system proxy when the connection dies. The system proxy keeps pointing at that connection, so apps that follow it lose internet instead of going out without a proxy.

While it is holding traffic, Status says "Internet on hold" with three choices: **Reconnect**, **Choose another connection**, or **Turn the proxy off** (apps then go out without a proxy). The alert bell shows it too. Local addresses, the home network, Tailscale and `.lab` stay direct.

| Event | What happens |
|---|---|
| The connection answers again | Internet comes back by itself |
| The Mac or the guard restarts | The system proxy stays on; traffic is held until the connection is ready |
| Choosing another connection | The new connection is tested first, then the system proxy moves to it. If that fails, it stays on the old one |
| Stopping or removing the connection in use | Refused until the system proxy is turned off |
| Turning off the system proxy | Always possible. Strict mode stays saved for next time |
| Turning off strict mode while holding | The guard soon turns off the system proxy; the panel asks first |

**Not covered** when only the system proxy is used: apps that do not follow the system proxy (terminal tools, UDP, apps with their own proxy settings), and networks that appear after the system proxy was turned on, such as an adapter you just plugged in. To cover the other apps too, use the **All apps** coverage; the same strict mode applies there.

## All apps

Passes the TCP connections of every app on the Mac to the chosen connection. Technically this is a TUN interface run by `mihomo`.

### Setting up and turning on

1. In the Status card choose **All apps**, type your Mac login password, then press **Set up**. The password is used once through `sudo` and is not stored. If this mode was off, it stays off. If you set it up again while it is on, all apps go out without a proxy for about half a minute, then the same connection is turned on again; if that fails, the Status card and the alert bell say so. To read the script first, open **Use Terminal instead**.
2. Turn the **Proxy** switch on. The panel checks the connection for about half a minute, then this mode stays on until you turn it off. Keep the page open meanwhile.
3. If the check fails, or your device can no longer reach the panel, this mode turns itself off within 3 minutes and the network goes back to how it was.

Only after the check passes does this mode turn on again when the Mac restarts. The time limit is enforced by a service on the Mac, so it holds even if the panel, Tailscale or the internet is down.

**Emergency stop**, in Terminal on the Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`. **Remove:** turn the proxy off, open **Limits, and how to stop All apps**, then press **Remove from this Mac** (it asks for the Mac login password once). After an emergency stop the service is loaded again only when the Mac restarts or you set it up again, and this mode stays off until you turn it on again.

### Layered with a VPN on the router

A VPN on the router (for example OpenClash) and All apps are two layers that can be used together:

- **The router layer** covers devices on the home network, following that router's rules. It does not come along when the Mac uses another network.
- **The Mac layer** covers the apps on this Mac, on any network. Sites see the IP of the chosen connection.
- Tailscale and the home network do **not** pass through the Mac layer. Your VPN server is also contacted directly from the Mac, so that goes through the router as usual.
- The panel **cannot check** the router layer. The "IP without a proxy" it measures may already be the router VPN's IP.

### When the connection dies

| Event | Strict mode on | Strict mode off |
|---|---|---|
| The connection does not answer | All apps are held until it recovers | After 45 seconds apps go out without a proxy; it turns back on after recovery |
| The TUN program stops by itself | Blocking routes that are already in place refuse the traffic; it tries again by itself | Apps go out without a proxy right away; it tries again and gives up after three failures |
| The check at turn-on does not finish within 3 minutes | The network goes back to normal | The network goes back to normal |
| Emergency stop, or turning the proxy off | The network goes back to normal | The network goes back to normal |

While traffic is held, Tailscale, the home network and `.lab` are designed to keep working.

**When traffic can still go out without a proxy, also in strict mode:**

- the first seconds of startup, before the service runs;
- connections that were already open before this mode was turned on, until they close;
- apps that bind themselves to Wi-Fi or Ethernet;
- while the root part is being set up again.

While strict mode is off, the panel itself sends one small question to Cloudflare (`1.1.1.1`) outside the proxy, when it is about to block somebody automatically or when you press **Check now**. See "Your home's internet connection" in the chapter Account and security.

### Other limits

- **UDP** (video calls, games) goes through the connection. The panel first tests whether the connection really carries UDP; if not, UDP is refused, not leaked, and the Status card says so. Tor does not carry UDP.
- **IPv6** to the internet is refused, and apps fall back to IPv4. Exception: Cloudflare WARP carries IPv6 itself.
- **Cloudflare WARP** switches to its full tunnel while All apps is on, because its local proxy only carries TCP. The Tailscale servers are excluded first, and if Tailscale still goes offline, turning it on is canceled. Connections between Tailscale devices can go through a relay, so remote screens can feel slower. The mode returns to Proxy when it is turned off. `ping` is answered on the Mac itself, so its delay is not the real one.
- **DNS** lookups by macOS also go through the connection, so the network operator cannot read or redirect them. Turn on **Encrypted DNS** in the DNS tab: automatic DNS from the router is still asked of the router, outside the connection. While Cloudflare WARP is in use, WARP itself handles DNS (through Cloudflare), and the provider you chose is used again afterwards. If the network's DNS answers with substitute `198.18.x.x` addresses (fake-IP from the router), this mode refuses to turn on with that reason.
- **WARP mode.** If another connection is chosen and the WARP app is installed, WARP must be in Proxy mode. Otherwise this mode refuses to turn on, because the two compete for the routes.
- **Docker containers** go out through a process on the Mac, so they should be covered. Prove it by checking the IP from inside a container.
- **Check IP** cannot measure the IP without a proxy while this mode is on.

### What runs as root

The panel and `macpanel` never hold root. Only the scripts in `/Library/MacPanelTun` and the copy of `mihomo` in the same folder run as root, all owned by root and not writable by your account. The copy is accepted only if its SHA-256 fingerprint matches the one written in the script. `brew upgrade` does not change it; when a MacPanel release brings a new version, the panel asks you to set up again.

Your account can only send short requests (try, keep, change, turn off) with a port number and the IP addresses of the VPN server. Accounts, passwords and server names are not sent. Other programs running in your account can send those requests too, so this mode protects against traffic taking the wrong path, not against malware on the Mac.

## WebRTC in the browser

Video calls in a browser (WebRTC) can use UDP directly, outside the system proxy, so a site can read the IP you have without a proxy. The **All apps** coverage closes this path for every browser. The **WebRTC** part of the Protection card only lists installed browsers. Closing this path can make video calls fail or run slower.

| Browser | What you can do |
|---|---|
| Firefox | A switch in the panel. Turns WebRTC off completely through a Firefox policy in your account, without administrator rights. The previous value is saved and restored when you turn it off. Applies after Firefox is reopened. |
| Chrome, Edge | Set it yourself: install Google's **WebRTC Network Limiter** extension, then choose **Use my proxy server (if present)** in every profile. |
| Brave | Set it yourself: `brave://settings/privacy`, **WebRTC IP handling policy**, **Disable non-proxied UDP**. |
| Safari | No official setting was found. Use another browser for sites that must not learn the IP you have without a proxy. |

The panel has no switch for Chrome, Edge and Brave. The rule those browsers must obey can only be set through a device profile with administrator rights, which the panel does not hold.

This closes only one path. Sites can still recognize you by signed-in accounts, cookies, time zone and browser traits.

## Encrypted DNS

Hiding the IP is not enough if DNS still leaks. Ordinary DNS (port 53) is unencrypted, and some network operators **intercept it and redirect it to their own resolver**, even when the computer asks `1.1.1.1`. As a result, checker sites may show the ISP's resolver even though your web IP has changed. WARP's `proxy` mode, for example, resolves site names through the system resolver, so those names get intercepted too.

The **Encrypted DNS** card under **System > DNS** sets up a local chain: the macOS resolver, then dnsmasq, then `dnscrypt-proxy`, which speaks DNS-over-HTTPS to the provider of your choice (Cloudflare, Quad9, or Google). DoH cannot be redirected the way ordinary DNS can.

- **Turning on:** press **Turn on encrypted DNS**, choose a provider, then type your Mac login password. The password is used once for a single `sudo` step (restarting dnsmasq) and is not stored. The panel installs `dnscrypt-proxy` through Homebrew if it is not there yet.
- **Safe against misconfiguration:** system DNS is only changed after the chain is proven to answer and `*.lab` names still resolve. If any stage fails, everything is rolled back and system DNS is not touched.
- **Guard and fallback:** dnsmasq tries DoH first and only falls back to the same provider's ordinary DNS if DoH does not answer (e.g. after the Mac restarts, before login, while the DoH agent is not running yet), so the internet and Tailscale do not drop. If the whole chain stays down for about a minute while the internet works, the original DNS is used **for the time being** and the card shows "On, on hold"; once the chain recovers, DNS is encrypted again by itself. While **All apps** is on, the same provider's ordinary DNS is used through the connection for that time, not the router's DNS. A network that is not ready yet (the Mac just started, the internet is down) changes nothing. While the fallback path or the original DNS is in use, DNS is unencrypted.
- **Turning off:** one button, no password. The DNS of each network service is restored exactly as it was (including "automatic").
- **Test for interception:** compares the resolver that outside sites see through ordinary DNS and through DoH. "Intercepted" means the resolvers differ and the ordinary one does not identify itself as the provider that was asked. If either path does not answer, the result is "cannot conclude", not a guess. While **All apps** is on there is nothing to test, because ordinary DNS is answered through the connection too.

Limits to be aware of: the operator can still see that you are using encrypted DNS, only the names are unreadable; the DoH provider you choose can see the names you look up; and dnsmasq also forwards non-`.lab` names to DoH for devices that use it as DNS over Tailscale. Test sites may show the old resolver for a while because of caching.

## Docker apps (from Terminal)

Docker containers do not follow the system proxy. The Proxy tab has no card for this; if an app is still routed through the panel's proxy, the tab shows a notice with a button to turn that off. Everything else is done with `macpanel warp app status | on | off`, which uses the chosen connection.

- **Catalog apps that support a proxy** (currently ScopeWeaver): `macpanel` writes the address `socks5://host.docker.internal:<port>` into the app's settings and restarts its container. A proxy you set yourself is saved and restored exactly when you turn this off.
- **Other Docker Compose projects:** your compose file is **not modified**. `macpanel` creates an extra file at `~/.config/macminiops/warp-compose/<project>.yaml` with the proxy variables and recreates the running services. Data in volumes is safe; data that exists only inside the container is lost. Turning it off deletes that file and recreates the services from the original file. Projects outside your home folder, or behind a symlink, are rejected.
- Turning it on only works if the chosen connection is serving and **reachable from inside the container**; `macpanel` tests this first.
- After you choose another connection, apps that are already on keep using the old one; turn them off and on again.
- All that is proven is that the setting is in place and the proxy is reachable. Some apps ignore proxy variables.

## From the terminal

```
macpanel warp sysproxy on | off | status     # system proxy through the chosen connection
macpanel warp strict on | off | status       # strict mode
macpanel tun status                          # All apps coverage
macpanel tun setup | remove                  # set up or remove (Mac login password)
macpanel tun script install | remove         # only print the script, to read and then run with sudo
macpanel tun trial                           # turn on for 3 minutes; turns itself off unless kept
macpanel tun keep | off                      # keep it on, or turn it off
macpanel webrtc status                       # installed browsers and what can be set
macpanel webrtc on | off firefox
macpanel warp ip                             # direct IP vs through the chosen connection (masked)
macpanel egress status                       # all connections; active: null = none chosen
macpanel egress add tor | custom ...         # register a connection (not started yet)
macpanel egress add proxy --name <name> < account.yaml              # accounts, subscription URL or Clash YAML from stdin
    [--tls ask|verify|insecure] [--allow-http]               # default ask: stop if an account wants its certificate unchecked
macpanel egress start | stop | remove | use | test <connection>
macpanel egress servers | delay | refresh <connection>            # list servers, test all delays, update the subscription
macpanel egress edit <connection> --name=<name>                   # change the display name
macpanel egress edit <connection> --config-stdin < account.yaml   # replace settings: tested first, old ones stay on failure
macpanel egress server add <connection> < account.txt             # add a server to a pasted account
macpanel egress server rename <connection> <server> <name>
macpanel egress server remove <connection> <server>
macpanel egress pick <connection> <key|server name|auto>
macpanel egress install-tool tor | custom | proxy   # install tor, gost or mihomo through Homebrew
macpanel warp status                         # combined status (JSON)
macpanel warp connect | disconnect
macpanel warp mode proxy                     # proxy | doh | dot; full tunnel modes are refused
macpanel warp install | uninstall [--password-stdin] [--dry-run]
macpanel warp app status                     # Docker apps that support a proxy
macpanel warp app on | off <app|compose-project>
macpanel doh status | on | off | test
```
