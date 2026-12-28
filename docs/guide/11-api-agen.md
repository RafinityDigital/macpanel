# API dan agen AI

Hampir semua yang dapat dilakukan di panel juga tersedia lewat API, sehingga skrip atau agen AI dapat mengendalikan panel. Yang sengaja tertutup disebut di bawah. Ada dua jalur: perintah `panelctl` dan HTTP langsung.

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
| `read` | Hanya membaca (GET). Log aplikasi dan PHP sebuah situs (`kind=app`, `kind=php`), log worker, cron, dan container, serta antrean Laravel, butuh `full`, karena bisa memuat data pengunjung |
| `operate` | Membaca, dan aksi yang tidak butuh verifikasi ulang: menambah situs dan database, mengubah pengaturan situs, mengaktifkan situs, membuat dump, memasang versi PHP atau runtime, menyalakan layanan atau container, memulai ulang worker |
| `full` | Semua di atas, plus aksi yang butuh verifikasi ulang: deploy, hapus, jeda situs, hentikan atau mulai ulang layanan, ubah config, pasang aplikasi, jalankan backup, pasang pembaruan. Penghapusan wajib menyertakan `confirm` berisi nama target |

Akun hanya-baca selalu mendapat tingkat `read`. **Tidak pernah tersedia lewat token**, apa pun tingkatnya:
- login, 2FA, kata sandi, profil, sesi, perangkat tepercaya, dan manajemen token (`/api/auth`, `/api/me`);
- riwayat login dan perangkat yang boleh membuka panel (`/api/security`), serta pengelolaan akun panel (`/api/accounts`);
- kredensial database (`creds`), kata sandi root database (`/api/dbroot`), dan isi `.env` situs;
- notifikasi ponsel (`/api/notify`);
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
```
Keluaran selalu JSON; kode keluar 0 bila sukses, 1 bila ditolak atau gagal, 2 bila salah pakai. Konfigurasi:
- `PANEL_URL` (bawaan: akhiran domain Mac ini, mis. `https://panel.lab`; di komputer lain isi sendiri bila akhirannya bukan `.lab`)
- `PANEL_TOKEN`, atau simpan token di `~/.config/macpanel/token` dengan izin 0600 (izin lebih longgar ditolak)
- `PANEL_CA`: berkas CA lokal bila perangkat belum memercayainya (mkcert terdeteksi otomatis)

Dari komputer lain, perintah ini hanya jalan bila perangkat itu ada di jaringan privat yang sama dan DNS-nya mengenali `panel.lab`.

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
