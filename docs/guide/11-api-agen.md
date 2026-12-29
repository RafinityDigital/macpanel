# API dan agen AI

Hampir semua yang dapat dilakukan di panel juga tersedia lewat API, sehingga skrip atau agen AI dapat mengendalikan panel. Yang sengaja tertutup disebut di bawah. Ada tiga jalur: perintah `panelctl`, MCP untuk agen AI, dan HTTP langsung.

## Token API
Buat di **Pengaturan > Token API** (butuh kata sandi ulang), atau di Terminal Mac ini:
```
alias panel=~/MacPanel/server/panel/panel
panel token create <pengguna> --name <nama> --scope read|operate|full [--days 90]
panel token list
panel token revoke <id>
```
Token tampil **sekali** dan hanya hash-nya yang disimpan. Berlaku 1 sampai 365 hari (bawaan 90), maksimal 10 aktif per akun, dapat dicabut kapan saja. Pemakaian terakhir (waktu dan IP) tercatat, dan setiap aksi ubah tercatat di Aktivitas sebagai `api_call` dengan nama token.

| Tingkat | Boleh |
|---|---|
| `read` | Hanya membaca (GET). Log aplikasi dan PHP sebuah situs (`kind=app`, `kind=php`), log worker, cron, dan container, antrean Laravel, serta query lambat database, butuh `full`, karena bisa memuat data pengunjung |
| `operate` | Membaca, dan aksi yang tidak butuh verifikasi ulang: menambah situs dan database, mengubah pengaturan situs, mengaktifkan situs, membuat dump, memasang versi PHP atau runtime, menyalakan layanan atau container, memulai ulang worker |
| `full` | Semua di atas, plus aksi yang butuh verifikasi ulang: deploy, hapus, jeda situs, hentikan atau mulai ulang layanan, ubah config, pasang aplikasi, jalankan backup, pasang pembaruan. Penghapusan wajib menyertakan `confirm` berisi nama target |

Akun hanya-baca selalu mendapat tingkat `read`. **Tidak pernah tersedia lewat token**, apa pun tingkatnya:
- login, 2FA, kata sandi, profil, sesi, perangkat tepercaya, dan manajemen token (`/api/auth`, `/api/me`);
- riwayat login dan perangkat yang boleh membuka panel (`/api/security`), serta pengelolaan akun panel (`/api/accounts`);
- kredensial database (`creds`), kata sandi root database (`/api/dbroot`), dan isi `.env` situs;
- notifikasi ponsel (`/api/notify`);
- sambungan keluar salinan uji (`/api/sites/{name}/preview/net`);
- melihat isi folder di Mac (`/api/sys/folder`, `/api/backups/folders/browse`);
- mengubah hal berikut (membacanya boleh): user database, ambang peringatan, tanda layanan yang disengaja terbuka, pembersihan disk, pemulihan dan uji pulih backup, pengingat repo git, pengingat dan jadwal pemeriksaan celah paket, melepas atau memindai disk eksternal, lokasi data Docker, log kunjungan situs (menghapus dan masa simpannya), serta riwayat (pekerjaan, peringatan, jejak audit, dan masa simpannya).

Fitur yang butuh kata sandi login Mac (mis. domain lokal, WARP, DNS terenkripsi) tetap memintanya di badan permintaan. Jangan berikan kata sandi itu ke skrip atau agen.

Perlakukan token seperti kata sandi: jangan ditempel ke chat atau repo, simpan di pengelola rahasia, dan cabut bila bocor.

## panelctl
```
panelctl whoami                     # siapa saya, tingkat token
panelctl routes [--filter /api/db]  # daftar endpoint yang tersedia
panelctl sites | dbs | services | backups | alerts | system
panelctl hw [--range 1h|24h|7d]     # suhu, kipas, daya, tekanan memori, SSD, perkiraan disk penuh
panelctl netmon [--range 1h|24h|7d] # Tailscale, internet, DNS
panelctl audit | jobs [--limit N] [--cursor C] [-q teks]   # riwayat berhalaman, terbaru dulu
panelctl site-add <nama> <folder|port> [--php 8.4]
panelctl site-action <nama> enable|disable           # disable: token full
panelctl site-remove <nama> --confirm <nama>        # token full
panelctl db-create <nama> [--engine mariadb|mysql|pgsql] [--env <berkas .env>]
panelctl db-dump <nama> [--engine ...]
panelctl db-drop <nama> --confirm <nama> [--engine ...]   # token full
panelctl service <id> start|stop|restart             # stop, restart: token full
panelctl backup-run                                  # token full
panelctl settings | set --name "..." --theme dark
panelctl get /api/...       panelctl post /api/... '{"kunci":"nilai"}'
panelctl job <id>                    # status satu pekerjaan
panelctl --wait ...         # tunggu aksi latar belakang selesai
panelctl mcp                # server MCP untuk agen AI (lihat di bawah)
```
Keluaran selalu JSON; kode keluar 0 bila sukses, 1 bila ditolak atau gagal, 2 bila salah pakai. Konfigurasi:
- `PANEL_URL` (bawaan: akhiran domain Mac ini, mis. `https://panel.lab`; di komputer lain isi sendiri bila akhirannya bukan `.lab`)
- `PANEL_TOKEN`, atau simpan token di `~/.config/macpanel/token` dengan izin 0600 (izin lebih longgar ditolak)
- `PANEL_CA`: berkas CA lokal bila perangkat belum memercayainya (mkcert terdeteksi otomatis)

Dari komputer lain, perintah ini hanya jalan bila perangkat itu ada di jaringan privat yang sama dan DNS-nya mengenali `panel.lab`.

## Agen AI lewat MCP
Agen yang mengenal MCP (Model Context Protocol), seperti Claude Code dan Hermes, dapat memakai panel lewat `panelctl mcp`. Agen mendapat daftar alat yang tetap, bukan akses bebas ke API. Tidak ada port yang dibuka: agen menjalankan perintah itu sendiri, dan perintah itu memakai API dengan token Anda.

1. Buat token tingkat `read` di **Pengaturan > Token API**.
2. Simpan token di Mac ini. Jalankan perintah berikut di Terminal, tempel token, lalu tekan Enter. Token tidak tampil dan tidak masuk riwayat Terminal:
```
mkdir -p ~/.config/macpanel
read -rs T; (umask 077; echo "$T" > ~/.config/macpanel/token); chmod 600 ~/.config/macpanel/token; unset T
```
3. Sambungkan agennya:
```
claude mcp add --scope user macpanel -- /opt/homebrew/bin/panelctl mcp
hermes mcp add macpanel -- /opt/homebrew/bin/panelctl mcp
```
Untuk agen lain, isi konfigurasi MCP-nya:
```
{"mcpServers": {"macpanel": {"command": "/opt/homebrew/bin/panelctl", "args": ["mcp"]}}}
```
Jangan menulis token di konfigurasi agen. Setelah mengganti token, sambungkan ulang agennya. Lakukan juga bila panel sedang tidak terjangkau saat agen dibuka, karena saat itu hanya alat tingkat `read` yang terlihat.

| Tingkat token | Alat yang terlihat oleh agen |
|---|---|
| `read` | `whoami`, `get_system`, `list_alerts`, `list_sites`, `get_site`, `get_site_logs`, `get_site_deploys`, `list_databases`, `list_services`, `list_tasks`, `list_backups`, `list_updates`, `get_waf_status`, `get_job` |
| `operate` | Semua di atas, plus `add_site`, `resume_site`, `create_database`, `dump_database`, `start_service` |
| `full` | Semua di atas, plus `pause_site`, `deploy_site`, `stop_service`, `run_backup`, `get_task_runs`. `get_site_logs` juga membaca log aplikasi dan PHP |

- Menjeda situs, deploy, serta menghentikan atau memulai ulang layanan wajib menyertakan `confirm` berisi nama yang sama.
- **Sengaja tidak ada alatnya**: menghapus, memulihkan, memasang pembaruan, mengubah firewall, akses, atau WAF, membuka situs ke publik, serta membaca `.env` dan kredensial. Kata sandi database baru tidak diberikan ke agen; lihat di **Database**, tombol **Akses**.
- Deploy dan backup berjalan di latar belakang. Agen mengikutinya dengan `get_job`.

### Seberapa besar kepercayaan yang diberikan
Mulailah dengan `read`, dan naikkan hanya bila perlu.
- **Yang membatasi agen adalah tingkat token, bukan daftar alatnya.** Agen yang boleh menjalankan perintah di Mac ini juga dapat membaca berkas token dan memakai `panelctl` untuk semua yang boleh dilakukan token itu. Dengan token `full`, itu termasuk menghapus situs dan database.
- Isi log ditulis oleh pengunjung dan bisa memuat kalimat yang mencoba menyuruh agen. Alat menandainya sebagai data, tetapi agen tetap bisa keliru. Karena itu biarkan agen bertanya sebelum memakai `pause_site`, `stop_service`, dan `deploy_site`.
- Setiap aksi ubah tercatat di Aktivitas dengan nama token. Beri tiap agen token sendiri, supaya terlihat siapa yang melakukannya dan bisa dicabut satu per satu.

### Dari komputer lain
Agen di komputer lain dapat menjalankan `panelctl mcp` di Mac ini lewat SSH. Token tetap di Mac ini, dan tidak ada yang perlu dipasang di komputer itu:
```
claude mcp add --scope user macpanel -- ssh mac /opt/homebrew/bin/panelctl mcp
```
`mac` adalah nama Mac ini di `~/.ssh/config` komputer tersebut. SSH harus masuk dengan kunci, tanpa menanyakan apa pun; coba dulu dengan `ssh mac /opt/homebrew/bin/panelctl whoami`. Tulis jalur lengkapnya, karena lewat SSH perintah Homebrew tidak ditemukan dengan nama pendek.

## HTTP langsung
Kirim header `Authorization: Bearer <token>` ke `https://panel.lab/api/...`. Tidak perlu cookie atau CSRF. `GET /api/routes` mengembalikan daftar endpoint. Kolom `min_scope` menyebut tingkat token yang dibutuhkan. Bila `min_actions` ada, tingkat itu hanya cukup untuk aksi yang disebut di sana (untuk log situs: nilai `kind`); sisanya di rute yang sama butuh `full`. Aksi latar belakang (pasang, backup, deploy) menjawab `202` dengan `job`; pantau di `GET /api/jobs/<id>`.

Contoh:
```
curl --cacert rootCA.pem -H "Authorization: Bearer $PANEL_TOKEN" https://panel.lab/api/sites
```

## Respons galat
| Kode | Arti |
|---|---|
| 401 | Token tidak valid, kedaluwarsa, atau dicabut |
| 403 | Tingkat token kurang, atau rute memang tidak tersedia lewat token |
| 429 | Terlalu banyak percobaan dari satu alamat; tunggu beberapa menit |
