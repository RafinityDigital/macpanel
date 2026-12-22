# Proxy and Cloudflare WARP

The **System, Proxy** tab manages Cloudflare WARP to hide your home IP from the sites you visit. The IP they see becomes a Cloudflare IP. This is **not anonymity**: the Cloudflare IP is shared and often recognized as WARP, and Cloudflare still sees the traffic.

## Why Proxy mode

WARP has two ways of working. **Full tunnel** mode takes over the routes and DNS of the entire computer. If the computer also uses Tailscale, the two collide: Tailscale loses UDP and goes offline, so remote access (including RustDesk over the Tailscale address) is cut as well. **Proxy** mode only creates a tunnel for apps that are pointed at a local SOCKS5 proxy, without touching system routes or DNS, so Tailscale stays normal.

For that reason the panel and `lab` **refuse** full tunnel modes (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`). Allowed modes: `proxy` (recommended), `doh`, `dot` (the last two are DNS only; your IP is not hidden).

## Cards in the panel

- **Cloudflare WARP**: status, connect and disconnect buttons, mode selection, and the proxy address (`socks5://127.0.0.1:<port>`).
- **macOS system proxy**: a switch that points apps that follow the macOS proxy settings (generally Chrome, Safari, and other Chromium browsers) to WARP without configuring each one. **Off by default.** Local addresses, the home network, the tailnet, and `.lab` domains are excluded (bypassed) so the panel and local sites stay reachable. Your previous proxy settings (including an office proxy) are saved and restored exactly when you turn it off.
- **Outbound IP check**: compares the IP that outside sites see without the proxy and through the WARP proxy. Addresses are partially masked and the result is "hidden" only if the IPs differ and WARP is actually active.

### Who follows the system proxy

The system proxy applies only to web traffic (TCP) from apps that choose to follow it. Command-line tools (`curl`, `git`, `brew`, `npm`), Go/Node programs, apps with their own proxy settings, and UDP traffic (WebRTC, RustDesk) do **not** follow it; point them manually at the proxy address on the WARP card. Because WebRTC does not follow it, sites such as whoer.net may still show your real IP. Routing all apps through WARP needs full WARP mode, which cuts Tailscale.

## Proxy sources: WARP, Tor, your own VPS, custom proxy

The **Proxy sources** card (at the top of the Proxy tab) chooses where the outbound IP comes from. Each source provides just one local port on `127.0.0.1`; the **active** source is used by the macOS system proxy and the Docker app proxy switch.

| Source | Cost | Notes |
|---|---|---|
| WARP | Free | Default. |
| Tor | Free | Installed through Homebrew. Slow, the IP changes, many sites block Tor exits, and security scans through Tor can be detected as attacks. It is "ready" only after bootstrap reaches 100%. |
| Your own VPS | Whatever you have | The Mac connects to the VPS over SSH (`ssh -D`); traffic exits with the VPS IP. No third party. |
| Custom proxy | From you | HTTP, HTTPS, or SOCKS5, optionally with a login. |

Free public proxies are deliberately not provided: their operators can see your traffic, and many are set up to snoop on or inject content.

- **Your own VPS:** the guide is the easiest way; see "Adding your own VPS" below. The private key must be in `~/.ssh` with permission 600 and no passphrase; only `ssh` and `ssh-keygen` read it. The VPS host key is **pinned**: the panel rejects a VPS whose fingerprint differs, and `ssh` runs with `StrictHostKeyChecking=yes` and a dedicated `known_hosts` file.
- **Custom proxy with a login:** the login is stored in a file with permission 600 and used by a local forwarder (`gost`, installed through Homebrew). The login does not appear in process arguments, in the registry, in the status sent to the panel, or in Docker containers.
- **Test:** the Test button exits through that source and compares with the direct IP (masked). For Tor it is also verified through `check.torproject.org`. If the result is "same", that source does not change the visible IP.
- **Changing the active source:** a system proxy that is currently on is immediately redirected to the new source. A Docker switch that is already on keeps using the old source; turn it off and on again to move it. The active source cannot be deleted.
- **State and use are separate:** the **In use** chip marks the active source, separately from the source's own state (WARP: Connected/Disconnected; others: Ready/Stopped). The WARP row has **Connect/Disconnect** buttons; **Use** is hidden on the source already in use.
- **Guard:** if the active source stops serving, the system proxy is turned off automatically so the internet does not go down with it (applies to all sources, not just WARP).
- All the panel can prove is the source's outbound IP; it cannot inspect the content of app traffic.

## Adding your own VPS

Choose **Add source**, type **My own VPS**, **Guided**:

1. **Address.** Enter a name, the host and the SSH port. The panel creates a dedicated key in `~/.ssh/macpanel_proxy_<name>`; an existing file is never overwritten.
2. **Command.** Copy the single command shown and paste it into the VPS terminal (bash or zsh). It downloads nothing and is safe to run again.
3. **Result.** Paste the line starting with `MACPANEL-PROXY` into the panel. The panel scans the VPS host key itself; if the fingerprint differs, nothing is saved. If it matches, the source is saved, started and tested.

**Fill in manually** is still there for an account and key you prepared yourself.

**Protection on the VPS.** The command creates the account `macpanel-proxy` (no sudo, password or shell) and a separate nftables table that only applies to that account: loopback, the addresses of the VPS itself, private networks, the tailnet and cloud metadata are refused; DNS to the VPS resolvers is allowed. Other firewall rules and `sshd_config` are not changed; if `AllowUsers` or another sshd setting is in the way, you are only told. Without nftables, systemd or an ED25519 host key, the command stops before changing anything. The undo command is in the guide and in the remove dialog. Not limited: the public IP of a VPS behind NAT when the host you entered is not that public IP, and Unix sockets on the VPS for someone who holds the key file.

**Status.** Exit IP, country, latency and "VPS internal access" are only measured after connecting or when you press **Test**. A disconnect reads "before ..." if nothing was watching at the time. When a source cannot connect, the reason is shown on it.

## Docker apps

The **Docker apps** card detects what is on the machine by itself: installed catalog apps that support a proxy (currently ScopeWeaver) and Compose projects that are running. Removed apps are not listed; when Docker is stopped the card says so, because nothing can be detected. A long list gets a search box and page buttons (5 rows per page). Its switch routes the app's traffic to its targets through the WARP proxy so your home IP is not visible. Apps like this often deliberately ignore the `HTTP_PROXY` environment variable and have their own proxy settings; the panel writes that setting into the app's database and then restarts its container. The value is always `socks5://host.docker.internal:<port>` (the Mac's address from inside the container), and that is the only value the panel can write.

- The switch can only be turned on if WARP is connected in Proxy mode and that proxy is **reachable from inside the container**; the panel tests this first.
- A proxy you have already set in the app yourself is saved and restored exactly when the switch is turned off. Turning the switch off does not touch a proxy that does not belong to the panel.
- What the panel can prove: the setting is saved, the app is running again, and the proxy is reachable from the container. The panel **cannot** inspect the content of app traffic, so a "via WARP proxy" display means the setting is in place, not that traffic was measured.
- The app's calls to local services (for example a language model on the Mac) are not moved.

### Other Docker projects (detected automatically)

The same card also lists Docker Compose projects that were **not** installed through the panel. The list is read from container labels in Docker, not from a fixed list, and is marked "From outside the panel". Its switch gives the running services proxy variables (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, and `NO_PROXY` for local addresses), because the WARP proxy port serves both HTTP and SOCKS5.

- Your compose file is **not modified**. The panel creates one extra file at `~/.config/macminiops/warp-compose/<proyek>.yaml` and runs `docker compose up -d` for the running services with both files. Turning the switch off deletes that file and recreates the services with the original file only, so your own previous proxy comes back exactly.
- Containers are **recreated**. Data in volumes is safe; data that exists only inside the container (without a volume) is lost. For that reason, turning it on asks you to type the project name.
- Only apps that read the proxy variables follow it; some apps deliberately ignore them.
- If you run `docker compose up` yourself without that extra file, the proxy does not apply; the status on the card follows what is actually in the container.
- Projects whose compose file is outside your home folder, or is a symlink, are rejected.

## Installing and removing WARP from the panel

If WARP is not installed yet, the WARP card shows an **Install WARP** form. The panel downloads Cloudflare's official package through Homebrew (checksum verified), checks that its signature is from Cloudflare, installs it with the macOS installer, registers, and sets **Proxy** mode. WARP is deliberately **not connected** yet: a fresh install defaults to full tunnel, which cuts Tailscale, so Proxy mode is set first and connecting is a separate step.

- Installation needs your Mac login password **once**. The panel passes it through stdin to one fixed command, does not store or log it, masks it from output, and limits wrong attempts (5 per 10 minutes, shared with the firewall helper).
- macOS may ask for approval of a network extension in System Settings. You must approve that yourself on screen; the panel cannot do it.
- **Remove WARP** (retype `warp`) restores the system proxy, disconnects WARP, deletes the registration, then uninstalls the app through Cloudflare's official uninstaller. A new registration is created if it is installed again.

## Automatic guard

A system proxy pointing at a dead WARP cuts the internet in the apps that follow it. For that reason, while the system proxy is on, a small LaunchAgent checks the WARP proxy every few seconds. The local WARP proxy sometimes refuses connections for a few seconds and then recovers by itself, so the guard only acts when WARP has not served for **45 seconds in a row**: the system proxy is turned off and the previous settings are restored. The guard keeps running, and once WARP has served steadily for **30 seconds** the system proxy is turned back on automatically (for up to 12 hours, after which the guard stops). If you turn the system proxy off yourself, or disconnect WARP through the panel or `lab`, the automatic restore is cancelled. Events are written to `~/Library/Logs/macminiops-warp-guard.log` (events only, no routine lines).

## From the terminal

```
lab warp status                  # combined status (JSON)
lab warp connect | disconnect
lab warp mode proxy              # proxy | doh | dot; full tunnel modes are refused
lab warp ip                      # outbound IP direct vs through the proxy (masked)
lab warp sysproxy on | off | status
lab warp app status              # Docker apps that support a proxy
lab warp app on | off <aplikasi|proyek-compose>
lab warp install | uninstall [--password-stdin] [--dry-run]
lab egress status                       # all proxy sources and which one is active
lab egress add tor | ssh | custom ...   # register a source (not started yet)
lab egress start | stop | remove | use | test <sumber>
lab egress install-tool tor | custom    # install tor or gost through Homebrew
lab egress vps prepare <name> --host <host> [--ssh-port N]   # create the dedicated key
lab egress vps script <name> [--undo] [--lang id|en]         # command for the VPS
lab egress vps finish <name> '<result line>'                 # verify, save, start, test
lab egress vps cancel <name>                                 # discard the setup
```

## Limits to be aware of

- Firefox and apps with their own proxy settings do not follow the system proxy; point them manually at the proxy address on the card.
- The system proxy applies only to traffic that respects the macOS settings. Apps that open direct connections do not follow it.
- Data savings and WARP speed depend on your network; the panel does not measure them.

## Encrypted DNS

Hiding the IP is not enough if DNS still leaks. Ordinary DNS (port 53) is unencrypted, and some network operators **intercept it and redirect it to their own resolver**, even when the computer asks `1.1.1.1`. As a result, checker sites still show the ISP's resolver, even though web IP traffic already goes through WARP. WARP's `proxy` mode resolves site names through the system resolver, so those names get intercepted too.

The **Encrypted DNS** card (at the bottom of the Proxy tab) sets up a local chain: the macOS resolver, then dnsmasq, then `dnscrypt-proxy`, which speaks DNS-over-HTTPS to the provider of your choice (Cloudflare, Quad9, or Google). DoH cannot be redirected the way ordinary DNS can.

- **Turning on:** choose a provider, type your Mac login password in the panel, press **Turn on**. The password is used once for a single `sudo` step (restarting dnsmasq) and is not stored. The panel installs `dnscrypt-proxy` through Homebrew if it is not there yet.
- **Safe against misconfiguration:** system DNS is only changed after the chain is proven to answer and `*.lab` names still resolve. If any stage fails, everything is rolled back and system DNS is not touched.
- **Guard and fallback:** dnsmasq tries DoH first and only falls back to the same provider's ordinary DNS if DoH does not answer (e.g. after a reboot, before login, while the DoH agent is not running yet), so the internet and Tailscale do not drop. If the whole chain is down, system DNS is restored automatically to its original value within seconds. While the fallback path is in use, DNS is unencrypted and the card shows "On, not answering".
- **Turning off:** one button, no password. The DNS of each network service is restored exactly as it was (including "automatic").
- **Interception test:** compares the resolver that outside sites see through ordinary DNS and through DoH. If they differ, your DNS is being intercepted. If either path does not answer, the result is "cannot conclude yet", not a guess.

Limits to be aware of: the operator can still see that you are using encrypted DNS, only the names are unreadable; the DoH provider you choose can see the names you look up; and an existing dnsmasq now also forwards non-`.lab` names to DoH for devices that use it as DNS over the tailnet. Test sites may show the old resolver for a while because of caching. From the terminal: `lab doh status`, `lab doh on`, `lab doh off`, `lab doh test`.

When the guard turns the system proxy off because WARP stopped answering, a warning shows in the alert bell on every page until the proxy is back on. After it comes back, the System proxy card shows how long it was off for 6 hours. Apps that were open while the proxy was off, browsers above all, may keep using direct connections: close and reopen them. The guard stops trying after 12 hours; after that, turn the proxy on from this card.
