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

The fonts in `site/fonts/`, for the introduction page, are Archivo, copyright 2020 The Archivo Project Authors, and IBM Plex Mono, copyright 2017 IBM Corp. Both are under the SIL Open Font License 1.1; the license texts are next to them. The icon in `site/favicon.svg` and `site/icon-180.png` is the one described above.

The Konsol style in `ui/src/skins.css` takes its gray steps, its blue, and its flat outlined cards from [Kumo](https://github.com/cloudflare/kumo). It is not made or endorsed by Cloudflare:

> MIT License Copyright (c) 2026 Cloudflare, Inc.
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice (including the next paragraph) shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The Repo style takes its colors and corner sizes from [Primer Primitives](https://github.com/primer/primitives). It is not made or endorsed by GitHub:

> The MIT License (MIT)
>
> Copyright (c) 2018 GitHub Inc.
>
> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

The Mainframe style takes its colors from the Gray 10 and Gray 100 themes of [Carbon](https://github.com/carbon-design-system/carbon), copyright IBM Corp., under the [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0). Some values were changed for contrast. It is not made or endorsed by IBM.

The rules in `internal/inspect/crs/` are the [OWASP Core Rule Set](https://github.com/coreruleset/coreruleset) and its [exceptions for WordPress](https://github.com/coreruleset/wordpress-rule-exclusions-plugin), unchanged, both under the Apache License 2.0; the license texts are next to them. Some rules in `internal/inspect/rules/` come from the recommended configuration of [Coraza](https://github.com/corazawaf/coraza), also under the Apache License 2.0.

## Built into the panel

These are in the finished panel: the package on the release page, or what `install.sh --build` makes on your Mac. This repository does not contain them.

| Component | License |
|---|---|
| React, React DOM, Scheduler | MIT |
| Lucide icons (`lucide-react`) | ISC |
| Fonts: Archivo, IBM Plex Mono, IBM Plex Sans, Plus Jakarta Sans (`@fontsource/*`) | SIL Open Font License 1.1 |
| `golang.org/x/crypto`, `net`, `sync`, `sys`, `term`, `google.golang.org/protobuf`, `rsc.io/binaryregexp`, `github.com/corazawaf/libinjection-go` | BSD-3-Clause |
| `modernc.org/sqlite`, `libc`, `mathutil`, `memory` | BSD-3-Clause |
| `github.com/google/uuid`, `github.com/remyoudompheng/bigfft` | BSD-3-Clause |
| `github.com/dustin/go-humanize`, `github.com/mattn/go-isatty`, `github.com/ncruces/go-strftime`, `github.com/petar-dambovaliev/aho-corasick`, `github.com/tidwall/gjson`, `match`, `pretty` | MIT |
| `github.com/corazawaf/coraza/v3`, `github.com/valllabh/ocsf-schema-golang` | Apache License 2.0 |

If you pass on a built panel (the `panel` binary or `ui/dist`), include their license texts. The packages on the release page have them in `THIRD-PARTY.txt`, which `scripts/third-party.py` makes from what is really in the build.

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
