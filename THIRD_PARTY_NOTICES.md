# Third-party notices

MacPanel is MIT licensed, see [LICENSE](LICENSE). It builds on the work listed here.

## Included in this repository

The key icon in `ui/public/favicon.svg` is `key-round` from [Lucide](https://lucide.dev):

> ISC License
>
> Copyright (c) 2026 Lucide Icons and Contributors
>
> Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted, provided that the above copyright notice and this permission notice appear in all copies.
>
> THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.

## Built into the panel on your Mac

`install.sh` downloads these and builds them into the panel. This repository does not contain them.

| Component | License |
|---|---|
| React, React DOM, Scheduler | MIT |
| Lucide icons (`lucide-react`) | ISC |
| Fonts: Archivo, Fraunces, IBM Plex Mono, IBM Plex Sans, Plus Jakarta Sans (`@fontsource/*`) | SIL Open Font License 1.1 |
| `golang.org/x/crypto`, `sys`, `term` | BSD-3-Clause |
| `modernc.org/sqlite`, `libc`, `mathutil`, `memory` | BSD-3-Clause |
| `github.com/google/uuid`, `github.com/remyoudompheng/bigfft` | BSD-3-Clause |
| `github.com/dustin/go-humanize`, `github.com/mattn/go-isatty`, `github.com/ncruces/go-strftime` | MIT |

If you pass on a built panel (the `panel` binary or `ui/dist`), include their license texts. They are in `ui/node_modules/<package>/LICENSE` and in the Go module cache (`go env GOMODCACHE`).

## Separate programs

MacPanel installs, starts, or configures these as separate programs. They come from Homebrew, npm, a Docker registry, or their own site, and keep their own licenses.

| Program | License |
|---|---|
| nginx, PHP, Apache httpd, Composer, Redis, MariaDB, MySQL, PostgreSQL | see each project |
| mihomo, dnsmasq, smartmontools, logrotate | GPL |
| cloudflared, Colima, dnscrypt-proxy, mkcert, macmon, age, mise, Mailpit, Tor, Tailscale | permissive (Apache-2.0, MIT, ISC, BSD) |
| Cloudflare WARP | proprietary, under Cloudflare's terms |
| Docker catalog: Gitea, Mailpit, pgAdmin, RustFS, Uptime Kuma | permissive (MIT, PostgreSQL, Apache-2.0) |
| Docker catalog: AdGuard Home, phpMyAdmin, ScopeWeaver, Vaultwarden | GPL or AGPL |
| Docker catalog: n8n, Redis Insight | source-available, not open source (Sustainable Use License, SSPL) |

## Trademarks

MacPanel is an independent project. It is not affiliated with, sponsored by, or endorsed by Apple, cPanel, aaPanel, Cloudflare, Docker, Tailscale, or any other company named here. Mac, Mac mini, MacBook and macOS are trademarks of Apple Inc. Other names belong to their owners and are used only to say what MacPanel works with.
