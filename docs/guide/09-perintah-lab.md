# Perintah lab

`lab` adalah perintah di Terminal yang dipakai panel di belakang layar. Anda juga dapat memakainya langsung. Semua perintah menolak argumen yang tidak valid dan bersifat idempoten.

## Uninstall

`lab uninstall` melepas MacPanel dan, bila diminta, aplikasi bundelnya. Tanpa `--apply` hanya mencetak rencana dan tidak mengubah apa pun, jadi selalu lihat rencananya dulu.

```
lab uninstall --level 1                      # rencana: panel saja
lab uninstall --level 2                      # rencana: + aplikasi dihentikan (paket dan data tetap)
lab uninstall --level 3 --backup-dir ~/Backups-macpanel   # rencana: semuanya
lab uninstall --level 1 --apply              # jalankan
```

- Rencana mencetak persis apa yang dilepas, lalu daftar "Tetap ada setelah tingkat ini". Pelepasan ditolak selama ada perubahan firewall yang menunggu dipertahankan. Tambahkan `--lang en` untuk mencetak rencana, pertanyaan, dan galatnya dalam bahasa Inggris; panel menambahkannya sendiri bila bahasanya Inggris.
- Bila mode semua aplikasi (TUN) terpasang, langkah pertama di tingkat 1 sampai 3 Anda jalankan sendiri: `sudo /bin/bash /Library/MacPanelTun/remove.sh`. Selama `/Library/MacPanelTun` masih ada, tidak ada yang dilepas, supaya Mac tidak kehilangan internet.
- **Tingkat 1**: LaunchAgent panel, situs `panel.lab` di nginx, proxy npm, backup harian, semua koneksi proxy (WARP, mihomo, `com.macminiops.proxy.*`), DNS terenkripsi, helper root firewall, kunci enkripsi panel di Keychain, cache dan log panel. Pengaturan proxy dan DNS macOS dipulihkan dulu; bila masih mengarah ke MacPanel, prosesnya berhenti sebelum koneksinya dilepas. **Blokir port, termasuk RustDesk, tetap berlaku.** Database, aplikasi, worker, cron, dan logrotate tetap berjalan. **Situs lain tetap dilayani, juga setelah nginx atau Mac dimulai ulang**: konfigurasi nginx, sertifikat, dan DNS `.lab` tidak dilepas. Bila nginx menolak konfigurasinya setelah situs panel dilepas, situs itu dikembalikan dan pelepasan berhenti sebelum agen panel dilepas. Salinan situs panel disimpan di `~/MacPanel/server/nginx/panel.conf.bak-<waktu>`. Untuk memasang panel lagi, jalankan `./install.sh` dari `~/MacPanel/server/panel`; konfigurasi nginx dan daftar perangkat yang boleh membuka panel dipakai lagi. Akun yang memakai 2FA perlu `panel user 2fa off <nama>` lalu `panel user 2fa on <nama>`, karena kunci enkripsinya ikut dihapus di tingkat 1.
- **Tingkat 2**: ditambah menghentikan dan melepas dari login nginx, PHP-FPM, database, Redis, Mailpit, Netdata, dnsmasq, Colima, 9router, Kuma, dan logrotate. Tautan `nginx.conf` ke `~/MacPanel` dilepas dan bawaan Homebrew dipulihkan. Worker dan cron dihentikan setelah definisinya disalin ke `~/MacPanel/server/saved-agents`. Blokir port dilepas, jadi port RustDesk dan port lain yang diblokir terbuka lagi ke jaringan rumah. Paket dan data tetap ada.
- **Tingkat 3**: ditambah backup akhir ke folder **di luar** `~/MacPanel` yang diverifikasi (hash dan keterbacaan arsip) sebelum apa pun dihapus, lalu paket Homebrew bundel, data database, CA mkcert, `~/.config/macminiops`, dan `~/MacPanel` dihapus. Anda harus mengetik ulang nama mesin (atau `--confirm-host NAMA`); `--yes` tidak melewati konfirmasi ini. Dibatalkan bila ruang kosong kurang atau backup gagal diverifikasi.
- Alat Docker (`colima`, `docker`, `docker-compose`, `lima`) **tidak ikut** dihapus di tingkat 3 kecuali Anda menambahkan `--with-docker-tools` atau menjawab ya saat ditanya; Anda mungkin memakainya di luar panel.
- Tingkat 1 sampai 3 tidak pernah menyentuh Tailscale (lihat tingkat 4 dan `lab tailscale` di bawah), aplikasi RustDesk, Hermes, Homebrew sendiri, dan toolchain (mise, go, node, composer).
- Jalankan sebagai pengguna biasa; `sudo` dipanggil per langkah dan meminta kata sandi Anda. Panel hanya menampilkan perintahnya (bagian bawah Pengaturan) dan tidak menjalankannya.
- Folder backup akhir berisi `config.tar.gz` yang memuat kredensial; simpan dengan hati-hati (izin 0600).

## Menutup port dari jaringan rumah

`lab firewall` memakai firewall bawaan macOS (pf) untuk menolak sambungan masuk ke satu port dari perangkat lain di LAN. Layanannya tetap berjalan; yang ditutup hanya jalur masuknya.

```
lab firewall block 8080 --dry-run   # lihat langkahnya, tanpa mengubah apa pun
lab firewall block 8080             # tutup (loopback dan tailnet tetap boleh)
lab firewall block 8080 --allow none  # tutup, hanya loopback yang boleh
lab firewall status                 # daftar port yang diblokir dan mana yang aktif di kernel
lab firewall verify                 # bukti aturan benar-benar aktif di kernel
lab firewall unblock 8080           # buka kembali
lab firewall install                # pasang helper SEKALI (sudo); sesudahnya tanpa sudo
lab firewall block 3000 --allow none --revert-after 60   # batalkan otomatis dalam 60 detik kecuali dikonfirmasi
lab firewall confirm                # tahan perubahan yang menunggu pengembalian otomatis
```

- **Pemasangan sekali**: `lab firewall install` meminta password `sudo` satu kali di terminal Anda, lalu memasang helper kecil milik root. Dari panel, isi password login Mac di kartu firewall: panel meneruskannya lewat stdin ke perintah yang sama (hanya perintah itu), tanpa menyimpan atau mencatatnya; percobaan salah dibatasi 5 kali per 10 menit. `lab firewall uninstall` (atau tombol Hapus) menghapus helper dan semua aturan tanpa `sudo`. Sesudahnya `block`, `unblock`, dan tombol di panel tidak lagi butuh `sudo`. Tanpa helper, perintah tetap jalan dengan `sudo` per langkah seperti sebelumnya.
- **Batas helper**: hanya mengubah daftar port (blokir dari LAN atau blokir total), tidak menerima perintah lain, dan hanya menjawab pengguna yang memasangnya. Panel sendiri tidak memegang hak root.
- **Perlindungan**: port 22 (SSH) tidak bisa diblokir. Port penting (53, 80, 443, 9100, 9101, 41641) hanya boleh diblokir dari LAN, bukan total. Blokir total lewat panel otomatis dibatalkan setelah 60 detik kecuali dikonfirmasi, supaya Anda tidak terkunci.
- Aturan dimuat ulang otomatis saat boot oleh LaunchDaemon. Saat boot, port ditutup lebih dulu lalu **menunggu Tailscale tanpa batas waktu**; begitu Tailscale siap, izin tailnet dipasang otomatis. Perubahan daftar port juga dimuat ulang tanpa restart.
- Konfigurasi pf yang ada dicadangkan (`.bak.<waktu>`) dan sintaks aturan diuji sebelum diganti.
- Port 22 (SSH) ditolak karena memblokirnya bisa mengunci Anda dari mesin sendiri.
- Menguji dari mesin ini lewat IP LAN tidak membuktikan port tertutup (sambungan lokal lewat loopback). Ujilah dari perangkat lain di jaringan yang sama.

## Website
```
lab site add <nama> <folder> [--php 8.4] [--wordpress] [--apache]
lab site list | remove <nama>
lab site enable|disable <nama>               # aktifkan / jeda
lab site cert <nama>                         # perbarui sertifikat
lab siteclone <asal> <tujuan> [--with-db]

### Apache (opsional, untuk `.htaccess`)

nginx tetap menjadi pintu depan (HTTPS dan pembatasan tailnet). Situs bertipe Apache dilayani Apache di `127.0.0.1:8080`, yang tidak bisa dijangkau dari jaringan.

```
lab app install httpd              # pasang Apache dari Homebrew (belum menyala)
lab service start httpd            # nyalakan (stop | restart juga ada)
lab site add blog ~/MacPanel/wwwroot/blog --apache [--php 8.4]
lab apache sites                   # daftar vhost Apache
lab apache config                  # bangkitkan ulang config dan uji sintaks
```

## Versi PHP CLI
```
lab php shims                       # pasang pemilih versi php (blok PATH di ~/.zshrc, dengan cadangan)
lab php default [8.3]               # tampilkan atau atur default global CLI
lab php which [folder]              # versi yang terpakai di folder dan alasannya
lab php status [--json]             # default, shim, dan versi web per situs
```

## Akses publik sementara
```
lab app install cloudflared        # pasang Cloudflare Tunnel (tanpa proses sendiri)
lab public on blog --ttl 120       # buka situs ke publik 120 menit (5-1440), mencetak alamat acak
lab public status [--json]         # tunnel aktif dan sisa waktunya
lab public off blog                # tutup satu situs (atau: lab public off --all)
```
Listener loopback per situs dibuat di `nginx/public/public-NAMA.conf` (di luar `sites/`, jadi tidak tampil sebagai situs; `nginx.conf` ditambah satu baris include dengan cadangan) dan dihapus otomatis saat tunnel berhenti. Situs sistem, proxy ke layanan internal, dan situs Apache ditolak.

Config Apache dibangkitkan oleh `lab` (jangan diedit tangan, akan ditimpa). `--apache` tidak digabung dengan `--wordpress` atau port proxy. Di panel: Website, Tambah situs, centang "Layani dengan Apache".
lab appinstall laravel|wordpress <nama> [--php 8.4] [--db mariadb|mysql]
```

## Database
```
lab db create <nama> [--engine mariadb|mysql|pgsql]
lab db list
lab db sizes                                   # ukuran tiap database per mesin (JSON, byte)
lab db active [mesin] [bin|formula|version]   # versi aktif tiap mesin database
lab db rehearse <mesin> <versi> [--json]      # latihan pindah versi mayor pada data live: HANYA MEMBACA, dump dihapus setelahnya
lab docker app list                           # katalog aplikasi Docker dan statusnya (JSON)
lab docker app versions <id>                  # versi yang bisa dipilih (rilis dan cabang)
lab docker app inspect <id>                  # tinjau image, port, volume, nama variabel .env sebelum memasang
lab docker app install <id> --ref <versi> [--accept-unverified]   # pasang; bendera wajib untuk aplikasi dari sumber luar
lab docker app source list|add <url>|sync <id>|remove <id>   # sumber katalog tambahan dari repo Git
lab docker app remove <id> [--delete-data --yes]   # hapus; data disimpan kecuali --delete-data
lab service autostart docker on|off|status   # Docker (Colima) naik sendiri saat login/reboot; tidak menyalakan/mematikan VM
lab docker location status|move <internal|/Volumes/nama>|forget-backup   # lokasi data Docker; move = hentikan, salin, cmp, alihkan, nyalakan; lokasi lama jadi cadangan
lab db versions <mesin>                       # versi tersedia dan terpasang (JSON)
lab db install <mesin> <versi>                # pasang formula tujuan saja, tanpa mengganti apa pun
lab db recover [mesin] [--yes]                # diagnosis (tanpa --yes) atau pemulihan sisa pindah versi yang terhenti di tengah jalan
lab db upgrade <mesin> <versi> [--rehearse-only] --yes   # alur terpandu panel: pasang, latih, lalu ganti
lab db switch <mesin> <versi> [--dry-run] [--yes]   # pindah versi mayor: bekukan tulis, salin, verifikasi, tukar layanan; gagal = kembali otomatis
lab db dump <nama> [--engine ...]
lab db restore <nama> [--engine ...] [--file <dump>]
lab db users <nama> [--engine ...]
lab db passwd <nama> [--engine ...]
lab db drop <nama> [--engine ...]
lab db passwd <nama> [--engine ...] [--password-stdin]   # sandi user proyek
lab db user list <db> [--engine ...]
lab db user add <db> <user> --privs ro|rw|all [--engine ...] [--password-stdin]
lab db user passwd|privs|remove <db> <user> [--engine ...]
lab db root-passwd --engine mariadb|mysql|pgsql [--password-stdin]
lab dbcfg get|set|slow mariadb|mysql|redis ...
lab redis password status|enable|disable
lab sys exposure
lab proxy status|enable|disable|purge
lab firewall status
lab firewall block <port> [--allow tailnet|none] [--dry-run]
lab firewall unblock <port>
lab firewall verify
lab uninstall [--level 1|2|3] [--backup-dir DIR] [--with-docker-tools] [--lang id|en] [--apply]
```
Kata sandi pilihan sendiri dibaca dari stdin (`--password-stdin`), tidak pernah lewat argumen. Tanpa itu, kata sandi acak dibuat dan dicetak sekali. Bawaan `--engine` adalah `mariadb`. Port: MariaDB 3306, MySQL 3307, PostgreSQL 5432.

## Runtime (PHP, Node, Go, Python)
```
lab php list | install <ver> | remove <ver>
lab ext list <ver> | install|remove|enable|disable <ver> <nama>
lab ini get <ver> | set <ver> kunci=nilai
lab composer status | install | update | run <situs> <langkah>
lab runtime list | install | use | remove <alat> <versi>
```

## Domain lokal (`lab domain`)

```
lab domain status            # JSON: akhiran sekarang, situs, DNS, resolver, rujukan .env (hanya membaca)
lab domain check test        # JSON: penilaian akhiran dan rencana nama baru (hanya membaca)
lab domain set test --dry-run  # tampilkan rencana tanpa mengubah apa pun
lab domain set test          # ganti akhiran; nama lama tetap dilayani berdampingan (butuh sudo)
lab domain set mycompany --accept-risk   # akhiran di luar daftar saran, risiko disetujui
lab domain finish            # matikan nama lama setelah semua perangkat berpindah
lab domain rollback          # batalkan migrasi yang belum selesai, pulihkan cadangan
```

Akhiran disimpan di `server/tld` (di bawah folder utama). Selama transisi nama lama ada di `server/tld-old`. Cadangan tiap langkah ada di `backup/domain-<waktu>-set|finish` (izin 0700). `set` mengubah nginx, sertifikat mkcert, `dnsmasq.conf`, `/etc/resolver/<akhiran>`, dan origin panel; kegagalan di tengah jalan memulihkan semuanya. `sudo` hanya untuk dnsmasq dan `/etc/resolver`; dari panel, password dikirim lewat stdin.

## Worker dan cron

Pengganti Supervisor dan crontab, dijalankan launchd (berjalan setelah Anda login di Mac mini).

```
lab worker add <nama> --type php|node|python|cmd --dir <folder> --cmd "<perintah>" [--php 8.4] [--procs 2] [--env KUNCI=nilai]
lab worker add <nama> --type shell --dir <folder> --script-stdin     # isi skrip dibaca dari stdin
lab job add <nama> ... <salah satu jadwal>
lab job add <nama> --type url --url https://situs.lab/schedule/run --cron @hourly
lab worker|job list | status | restart | remove | logs
lab worker|job enable <nama>                                        # nyalakan yang tersimpan mati (hasil pemulihan)
```

**Tipe tugas**

| Tipe | Isi | Batasan |
|---|---|---|
| `shell` | Skrip zsh beberapa baris, disimpan di `~/MacPanel/server/tasks/<nama>.sh` (hanya bisa dibaca Anda), dijalankan di folder kerja | Bebas (pipa, pengalihan, variabel). Maks 20000 byte. Lewat panel butuh kata sandi ulang dan tercatat |
| `php`, `node`, `python` | Satu perintah, mis. `php artisan schedule:run` | Program pertama harus sesuai tipe; tanpa kutip, pipa, atau `$`; flag kode sebaris (`-r`, `-e`, `-c`) ditolak |
| `url` | Meminta alamat `http(s)` lewat curl (batas 120 detik) | Tanpa spasi atau kutip |

**Jadwal cron job** (pilih satu): `--every 5m` atau `2h` (tiap N menit atau jam), `--at 03:00` (harian), atau `--cron "<5 kolom>"`.

`--cron` memakai format `menit jam tanggal bulan hari`, dengan `*`, daftar `1,15`, rentang `8-17`, langkah `*/10` atau `8-17/2`, dan nama singkat (`mon-fri`, `jan`). Alias: `@hourly`, `@daily`, `@weekly`, `@monthly`, `@yearly`, dan `@reboot` (saat login). Contoh: `*/15 8-17 * * 1-5` (tiap 15 menit pada jam kerja), `0 3 1 * *` (tanggal 1 pukul 03:00).

Dua batas yang sengaja ditolak, bukan diterjemahkan diam-diam, karena launchd berbeda dari cron:
- Tanggal **dan** hari-dalam-minggu tidak boleh sama-sama dibatasi (cron memakai OR, launchd memakai AND).
- Ekspresi yang meluas lebih dari 500 entri jadwal ditolak; perjarang menit atau jam.

Zona waktu mengikuti Mac mini. Daftar `lab job list` memisahkan jadwal dan perintah dengan tab.

**Saran untuk proyek Laravel**

```
lab laravel detect      # JSON: proyek Laravel di nginx dan saran scheduler/worker (hanya membaca)
```

Di menu **Worker dan cron**, kartu **Proyek Laravel** memakai hasil perintah ini. Proyek dikenali dari situs nginx yang `root`-nya folder `public/` di bawah `~/MacPanel/wwwroot` dan punya `artisan`. Saran dibuat dari isi proyek, bukan tebakan:

| Bagian | Disarankan bila | Tidak perlu bila |
|---|---|---|
| Scheduler (cron `php artisan schedule:run` tiap menit) | Kode punya tugas terjadwal (`$schedule->command(...)` di `app/Console/Kernel.php` atau `Schedule::command(...)` di `routes/console.php`; baris yang dikomentari tidak dihitung) dan belum ada cron job-nya | Tidak ada tugas terjadwal |
| Worker queue (`php artisan queue:work`, atau `horizon` bila `laravel/horizon` terpasang) | `QUEUE_CONNECTION` bukan `sync`/`null` **dan** ada kode yang mengirim job (`ShouldQueue`, `dispatch`) | `QUEUE_CONNECTION=sync` (job jalan langsung di request), atau tidak ada kode yang mengirim job |

Bila kode mengirim job tetapi `.env` tidak punya `QUEUE_CONNECTION`, statusnya **Periksa**. Dari `.env` hanya nilai `QUEUE_CONNECTION` yang dibaca. Tombol **Buat scheduler** / **Buat worker** membuka dialog yang menampilkan nama, folder, perintah, dan jadwal sebelum dibuat (memakai `lab job add` / `lab worker add` yang sama); **Tetap buat** tersedia juga untuk yang tidak disarankan. Tidak ada yang dibuat otomatis.

## Aplikasi dan Docker

```
lab appinstall go|python|nextjs <nama> [--runtime <versi>] [--port <port>]
lab docker status|overview|stats
lab docker container start|stop|restart|remove|logs <nama>
lab docker image pull|remove <ref> | prune
lab docker compose list | up|down|ps|logs <proyek>
```

## Layanan dan aplikasi
```
lab service list
lab service start|stop|restart|logs <nama>
lab app install|remove <nama>
lab nginx test | reload
```

## Pasang ulang dan pulihkan
```
lab setup check [--json]                     # periksa tiap bagian; kode keluar 1 bila panel tidak bisa dipakai
lab setup agents | certs | workers           # jadwal backup dan rotasi log | sertifikat yang hilang | worker yang disimpan uninstall tingkat 2
lab setup db mariadb|mysql|pgsql             # pasang satu database di loopback; data yang ada tidak ditimpa
lab setup stack [--php 8.4,8.5] [--db ...] [--yes]   # PHP, database, Redis, Composer, runtime; tanpa --yes hanya rencana
lab restore plan [backup] [--json]           # bandingkan backup dengan Mac ini (hanya baca)
lab restore packages [backup] [--casks] [--yes]      # pasang paket dari manifest
lab restore db <mesin> [backup] [--yes]      # muat dump, hanya ke mesin yang masih kosong
lab restore list | check | show [backup]     # backup di semua disk | periksa keutuhan dan baca isinya | isi dan hasil (JSON)
lab restore apply [backup] --sites ... --dbs ... --tasks ... [--key-stdin] [--no-build] [--yes]   # pulihkan yang dipilih; tanpa --yes hanya rencana
```
Tambahkan `--lang en` untuk keluaran bahasa Inggris. Langkah lengkapnya ada di bab Pasang ulang.

## Backup dan pembaruan
```
lab backup run | list | prune | delete | ls | extract
lab backup config                            # jadwal dan retensi
lab backup loc list|set|move|forget           # lokasi backup tunggal (internal atau /Volumes/<disk>), pindahkan backup lama
lab backup dest status|set|clear              # tujuan offsite (--dir /Volumes/<disk>/...) dan kunci publik age (--age-recipient age1...)
lab update check [--json]                    # dikelompokkan: runtime, layanan, aplikasi, alat, pustaka, panel
lab update plan <target> [--json]            # rencana (hanya baca): diminta, dependent yang ikut naik, pin dilepas sementara, layanan di-restart, yang dilewati
lab update apply <paket> [--allow-pinned] [--allow-major] [--no-backup] [--dry-run]   # target: formula, mise:<alat>, npm:<aplikasi>, lib:all; --allow-major untuk npm (data dicadangkan), alat CLI, dan pustaka yang dilewati hanya karena mayor; kode keluar 3 = sebagian berhasil
lab update auto status|preview [--json]      # pembaruan otomatis: keadaan, atau penilaian aman/tidak tiap pembaruan sekarang (hanya baca)
lab update auto on|off|set [--mode install|notify] [--every weekly|daily] [--day sun..sat] [--time JJ:MM]   # bawaan mati; on memasang LaunchAgent, off menghapusnya
lab update auto ack                          # lanjutkan setelah kegagalan
lab update inventory [--json]                # semua paket Homebrew terpasang: jenis, pin, dipakai oleh, usang, boleh dihapus/alasan terkunci (hanya baca)
lab pkg remove <nama> [--cask] [--json]      # rencana hapus satu alat CLI atau aplikasi Mac: ukuran, pustaka yatim, baris Brewfile (hanya baca)
lab pkg remove <nama> [--cask] --yes         # jalankan: cek diulang, brew uninstall tanpa --force/--zap, lalu baris Brewfile dihapus (cadangan .bak-<waktu>)
lab pkg autoremove [--json]                  # pratinjau pustaka tak terpakai (brew autoremove --dry-run) beserta ukuran
lab pkg autoremove --yes --expect <kode>     # jalankan; ditolak bila daftar berubah atau berisi paket yang dipakai MacPanel
lab update apply newver:mise:<alat>@<seri>   # pasang seri baru berdampingan (node@28, python@3.15); default tidak berubah
lab update apply newver:php:<seri>           # PHP seri baru (mis. 8.7): seri lama dilepas ke php@X.Y, semua FPM berdampingan
lab update pin <formula> [--off]             # tahan formula Homebrew (mis. composer) agar tidak ikut naik versi mayor
lab php rotate [--dry-run]                   # lepas seri PHP lama dari formula php ke php@X.Y (berdampingan)
```

## Sistem
```
lab sys procs [--all] | disk | security | docker | dns | stats | kill | hw | ssd | net [--dns-name nama]
```


## Ruang disk dan memori (`lab clean`, `lab mem`)

Tersedia juga di panel: **Sistem → Ruang disk** dan **Sistem → Memori**.

- `lab clean scan`: mengukur katalog lokasi yang dikenal, ditambah subfolder langsung `~/Library/Caches` dan `~/.cache` yang ditemukan otomatis (aplikasi baru ikut terdeteksi tanpa perubahan kode), lalu menyimpan hasilnya. Hanya membaca.
- `lab clean last`: menampilkan hasil analisis terakhir.
- Katalog juga memuat **Semua cache build Docker** (tingkat Hati-hati; bisa membebaskan beberapa GB, build berikutnya lebih lambat) dan **Versi lama paket Homebrew** (setara `brew cleanup`). Keduanya dihitung ukurannya sebelum dihapus; Docker harus hidup.
- `lab clean run <id> [<id> ...]`: **pratinjau** apa yang akan dibersihkan. Tambahkan `--apply` untuk benar-benar menghapus. Entri tingkat Hati-hati juga butuh `--confirm-careful`. Cache terdeteksi berkelas Tinjau butuh `--confirm-review`; kelas Terkunci (cache sistem Apple, aplikasinya sedang berjalan, tidak terbaca penuh) tidak pernah dihapus.
- `lab clean whitelist list|add <id>|remove <id>`: daftar **perlindungan**. Entri yang dilindungi tidak pernah dibersihkan, walau dipilih atau disebut langsung di `lab clean run` (dilewati dengan alasan "dilindungi"). Hanya entri yang bisa dihapus yang bisa dilindungi (entri "hanya ditampilkan" memang tidak pernah dihapus). Di panel: tombol **Lindungi** di tiap baris. Berkas daftar (`clean-whitelist.json`, izin 0600) yang rusak atau tidak terbaca **menghentikan** pembersihan, bukan dianggap kosong; perbaiki atau hapus berkas itu.
- `lab clean history [--limit N]`: riwayat pembersihan nyata (pratinjau tidak dicatat) beserta total ruang yang dibebaskan. Hanya id entri, ukuran, dan alasan dilewati yang disimpan, tidak pernah jalur berkas; 200 catatan terakhir. Di panel: kartu **Riwayat pembersihan**.
- Pengaman penghapusan: folder entri yang terlalu dekat ke akar disk atau sama dengan folder rumah ditolak sebelum ukurannya dihitung, dan tiap anak dicek ulang tepat sebelum dihapus. Symlink hanya dihapus tautannya, tidak targetnya.
- `lab clean installers scan` dan `lab clean installers trash <id> [<id> ...] [--apply]`: mencari installer lama (`.dmg`, `.pkg`, `.mpkg`, `.iso`, `.xip`) di `~/Downloads` dan `~/Desktop` (satu tingkat subfolder), lalu **memindahkannya ke Tempat Sampah** (bukan menghapus permanen; pulihkan manual dari Tempat Sampah, "Put Back" Finder tidak tersedia). Symlink, file tersembunyi, dan file yang diubah kurang dari 10 menit lalu tidak ikut. Perintah hanya menerima **id** dari `scan`, tidak pernah jalur; `trash` memindai ulang dan mengecek ulang tepat sebelum memindahkan. Folder yang tidak diizinkan dibaca macOS dilaporkan, bukan dianggap kosong. Di panel: kartu **Installer lama**.
- `lab clean apps scan|last` dan `lab clean apps remove <id> [<id> ...] [--apply]`: memindahkan aplikasi macOS milik Anda ke **Tempat Sampah** (rename, bukan hapus permanen) beserta sisa yang aman dibuat ulang, **tanpa `sudo`**. Pemindaian membaca `*.app` tingkat atas di `/Applications` dan `~/Applications` (bundle id dari `Info.plist`) dan menyimpan hasilnya di `~/.config/macminiops/clean-apps.json` (0600). Status tiap aplikasi: **bisa dihapus**, **butuh admin** (bukan milik Anda atau folder induk tak bisa ditulis, mis. aplikasi App Store), **dilindungi** (`com.apple.*` serta aplikasi yang dipakai mesin ini: Hermes, RustDesk, Tailscale, Cloudflare), **sedang berjalan**, **proses belum diperiksa** (daftar proses tak terbaca, semua dianggap tidak aman), atau **tidak terbaca** (`Info.plist` rusak). Hanya yang bisa dihapus yang dapat dipilih, maksimal 10 sekaligus. Yang dipindah: aplikasinya dan sisa milik bundle id itu di `Library/Caches`, `Library/Saved Application State`, `Library/HTTPStorages`, dan `Library/WebKit`. **Dipertahankan dan hanya dilaporkan** (data dan pengaturan pribadi): `Application Support`, `Preferences`, `Containers`, dan LaunchAgent berlabel sama. Klien hanya mengirim id (`ap:` + 12 heksadesimal dari hash jalur); `remove` memindai ulang dan mengecek ulang tepat sebelum bertindak (bukan symlink, bundle id masih sama, tidak berjalan). Ukuran yang dilaporkan hanya yang benar-benar berhasil dipindah. "Put Back" Finder tidak tersedia; kembalikan dengan memindahkan dari Tempat Sampah ke folder Aplikasi. Di panel: kartu **Aplikasi**; memindahkan meminta ketik kata konfirmasi dan verifikasi ulang password.
- `lab clean agents scan` dan `lab clean agents disable|trash <id> [<id> ...] [--apply]`: jadwal otomatis (LaunchAgent) milik Anda di `~/Library/LaunchAgents` yang **programnya sudah tidak ada** ("yatim"), sehingga gagal setiap kali waktunya tiba. Yatim hanya bila program berupa jalur absolut yang benar-benar hilang; plist tanpa `Program`/`ProgramArguments`, berjalur relatif, atau tak terbaca ditandai **tidak bisa dipastikan** dan tidak pernah diproses. Label `com.macminiops.*` (infrastruktur sendiri) dan `com.apple.*` **dilindungi**. `disable` menghentikan jadwal (`launchctl bootout`) lalu mengganti nama berkas menjadi `.plist.disabled` (launchd mengabaikannya; kembalikan namanya lalu login ulang untuk mengaktifkan lagi). `trash` menghentikan lalu memindahkan berkas ke Tempat Sampah. Klien hanya mengirim id (`la:` + 12 heksadesimal dari hash label), dan aksi mengecek ulang tepat sebelum bertindak (bukan symlink, program masih hilang). Tanpa `--apply` hanya pratinjau. Tanpa `sudo`.
- `lab clean optimize scan` dan `lab clean optimize run <id> [<id> ...] [--apply]`: tugas pemeliharaan tingkat pengguna, semuanya opt-in dan tanpa `sudo` atau akses jaringan. Ada dua: `op:saved-state` (hapus folder `*.savedState` di `~/Library/Saved Application State` yang tidak berubah 30 hari atau lebih; dilewati bila aplikasinya tampak berjalan atau daftar proses tak terbaca) dan `op:ql-cache` (reset cache thumbnail Quick Look lewat `qlmanage -r cache`; ukuran yang dilaporkan adalah selisih nyata sebelum dan sesudah, termasuk 0). Tugas yang butuh `sudo` atau memutus jaringan (flush DNS atau routing, reindex Spotlight, font cache) sengaja tidak ada. Di panel: kartu **Pemeliharaan** dan **Jadwal otomatis (LaunchAgent)**; setiap aksi meminta ketik kata konfirmasi dan verifikasi ulang password.
- `lab clean purge scan|last` dan `lab clean purge run <id> [<id> ...] [--apply]`: menghapus **`node_modules`** (induknya punya `package.json`) dan **`vendor`** (induknya punya `composer.json`) milik proyek yang **tidak aktif**, yang bisa dipasang ulang dari lockfile (`npm install`, `composer install`). Pencarian maksimal 60 detik dari folder rumah (kedalaman 6; `~/Library`, folder tersembunyi, `~/MacPanel`, symlink, dan perangkat lain dilewati), hasilnya disimpan di `~/.config/macminiops/clean-purge.json` (0600). Sebuah folder hanya bisa dihapus bila **semua** syarat terpenuhi, dan bila tidak yakin dianggap tidak memenuhi:
  - proyeknya punya lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock(b)`, atau `composer.lock`);
  - **tidak dilayani nginx**: `root` atau `alias` di konfigurasi nginx (termasuk situs yang dimatikan) dan seluruh `~/MacPanel`; bila konfigurasi tidak terbaca, semuanya dianggap dilayani;
  - **tidak dipakai proses**: tidak ada proses yang folder kerjanya (cwd, dibaca lewat `lsof`) berada di dalam proyek; bila daftar proses tidak terbaca, semuanya dianggap dipakai. Proses yang folder kerjanya di folder induk (misalnya `~`) tidak memblokir;
  - **tidak aktif 30 hari**: tidak ada perubahan pada folder proyek, isi tingkat atasnya, lockfile, atau `.git` (perubahan di dalam `node_modules`/`vendor` tidak dihitung).
  
  Klien hanya mengirim id (`pg:` + 12 heksadesimal dari hash jalur relatif), tidak pernah jalur. `run` memindai ulang, hanya bertindak pada id berstatus layak, lalu mengecek ulang tepat sebelum menghapus (bukan symlink, di bawah folder rumah, nama dan manifest benar, lockfile masih ada). Tanpa `--apply` hanya pratinjau. Penghapusan **permanen** tetapi hanya folder dependensi: file proyek dan lockfile tidak disentuh, dan symlink di dalamnya hanya dihapus tautannya. Alasan dilewati: `served`, `running`, `procs`, `nolock`, `recent`, `gone`, `changed`. Hasil nyata dicatat di riwayat pembersihan (hanya id dan ukuran), dan folder yang sudah terhapus dicoret dari hasil pencarian tersimpan. Di panel: kartu **Dependensi proyek** (status tiap folder ditulis; yang tidak layak tidak bisa dicentang), hapus meminta ketik kata konfirmasi dan verifikasi ulang password.
- `lab clean large scan` dan `lab clean large last`: mencari file besar (200 MB ke atas) di folder rumah, maksimal 60 detik, 50 teratas, lalu menyimpan hasilnya (JSON, `~/.config/macminiops/clean-large.json`, 0600). **Hanya membaca**: tidak ada yang dihapus atau dipindah. Ukuran adalah ruang yang benar-benar terpakai di disk (bukan ukuran semu, jadi file sparse tidak menyesatkan). `~/Library`, Tempat Sampah, symlink, dan folder di perangkat lain dilewati. Bila waktunya habis, hasil ditandai tidak lengkap; folder yang ditolak macOS dilaporkan. Di panel: kartu **File besar** (jalur, ukuran, kapan terakhir diubah, tombol **Salin jalur**). Nama yang memuat runtutan panjang (40+ karakter alfanumerik, mis. hash `.git/objects/pack`) disamarkan oleh filter rahasia panel, dan barisnya tidak punya tombol salin; cari berkas itu di Finder berdasarkan ukurannya.
- `lab sys vol scan /Volumes/<nama>` dan `lab sys vol last`: menghitung pemakaian per folder di akar satu disk eksternal yang terpasang sekaligus file 200 MB ke atas (maksimal 180 detik, hanya membaca), lalu menyimpannya per disk di `~/.config/macminiops/vol-scan/` (0600). Jalur ditolak bila bukan disk eksternal yang sedang terpasang. `last` menampilkan semua hasil tersimpan (JSON).
- `lab sys drive list`: semua disk eksternal fisik yang tercolok beserta volumenya, terpasang atau belum (JSON; dari `diskutil list -plist external physical` dan `diskutil info -plist`). `lab sys drive check <id> [--eject]`: apakah volume (atau seluruh disk fisiknya) aman dilepas: Docker yang berjalan, backup yang berjalan, file terbuka (JSON). `lab sys drive mount <id>`, `lab sys drive unmount <id> [--force]`, `lab sys drive eject <id> [--force]`: pasang, lepas (disk tetap tercolok), atau keluarkan disk fisiknya; tanpa sudo, `--dry-run` hanya menampilkan perintah. `<id>` adalah pengenal volume seperti `disk5s1` dan harus milik disk eksternal fisik; disk internal ditolak. `--force` hanya melewati file yang masih terbuka, tidak pernah Docker atau backup yang berjalan.
- `lab mem top`: ringkasan memori, pemakai terbesar per layanan, dan saran penghematan.
- `lab mem swap`: swap terpakai dan total, RAM bebas, tekanan memori menurut macOS, dan sampai 8 proses pemegang memori terkompresi/swap terbesar (kolom CMPRS `top`, 20 MB ke atas) beserta jenisnya: layanan panel (proses anak digabung), aplikasi, macOS, atau proses latar root. Hanya membaca, tanpa sudo (JSON).

Tiga tingkat, ditetapkan oleh katalog di kode (bukan jalur bebas dari masukan):

| Tingkat | Isi | Perlakuan |
|---|---|---|
| Aman | cache yang dibuat ulang otomatis (Go, Homebrew, npm, pnpm, pip/uv, Composer, node-gyp, golangci-lint, cache proxy npm, Tempat Sampah, log lama berputar) | bisa dipilih langsung; yang dihapus isinya, foldernya tetap ada |
| Hati-hati | folder sekali pakai di `backup/` (`migrasi-*`, `unduh-mac`, `pre-macpanel-*`); cache image Colima (dipakai untuk membuat ulang disk boot VM; Colima tidak mengunduhnya ulang sendiri) | satu per satu; di panel nama folder harus diketik ulang |
| Hanya ditampilkan | data Hermes, Dokumen, situs, data database, backup rutin, data Docker, Aplikasi | tidak pernah dihapus |

Aturan keamanan:
- Entri dilewati bila proses terkait sedang berjalan (mis. `go`, `brew`, `npm`).
- Symlink tidak pernah diikuti keluar dari jalur entri.
- Ukuran yang tidak terbaca (izin macOS) ditandai "sebagian", tidak ditebak.
- Bagian sistem macOS yang butuh Full Disk Access tidak ikut dihitung.
- Menghapus dari panel butuh verifikasi kata sandi ulang dan tercatat di Aktivitas. Token API tidak boleh memicu penghapusan.

Memori: macOS memakai RAM kosong sebagai cache file, jadi angka "terpakai" yang tinggi belum berarti masalah. Lihat **tekanan memori** dan swap. Saran penghematan hanya menyebut layanan opsional yang berjalan dan versi PHP-FPM yang tidak dipakai nginx (socket situs dan snippet seperti Adminer dipetakan ke versinya).


## Tailscale (`lab tailscale`, `lab uninstall --level 4`)

Dari luar rumah, panel dan SSH dijangkau lewat Tailscale, jadi Tailscale diperlakukan terpisah dari tingkat 1-3.

- `lab tailscale status`: terpasang atau tidak, daemon sistem, dan status tailnet. Hanya membaca.
- `lab tailscale devices`: perangkat di tailnet (nama, OS, IP Tailscale, online) sebagai JSON. Hanya membaca; dipakai panel untuk memberi nama pada IP sesi dan untuk daftar perangkat yang boleh membuka panel.
- `lab tailscale install`: rencana pemasangan (paket Homebrew + daemon sistem yang hidup sejak boot). Tambahkan `--apply` untuk menjalankan. Langkah `sudo` dipanggil per langkah dengan perintah tetap. Login ke tailnet (`tailscale up`) membuka browser dan **harus Anda lakukan sendiri**; tidak pernah dijalankan otomatis.
- `lab tailscale start|stop|restart --apply`: menjalankan, menghentikan, atau memulai ulang daemon (layanan sistem, butuh sudo). `lab tailscale down --apply`: keluar dari tailnet tanpa menghentikan daemon. Tanpa `--apply` hanya rencana. `stop` dan `down` memutus akses jarak jauh, jadi menolak berjalan dari sesi SSH yang lewat tailnet kecuali dengan `--allow-remote-cut`.
- Login ke tailnet (`tailscale up`) membuka browser dan tidak pernah dijalankan otomatis.
- `lab uninstall --level 4`: melepas **hanya** Tailscale (hentikan daemon, hapus paket). Panel, situs, database, backup, dan `/etc/resolver` tidak diubah. Tanpa `--apply` hanya rencana.

Pengaman tingkat 4: akses jarak jauh berakhir setelahnya, jadi perintah menolak berjalan dari sesi SSH yang masuk lewat tailnet (sesi akan putus di tengah jalan) kecuali `--allow-remote-cut`, dan meminta Anda mengetik ulang nama mesin. Perangkat tetap tercatat di admin console Tailscale sampai Anda menghapusnya di sana. Versi aplikasi (bukan Homebrew) dilepas lewat Finder.

## Filter daftar di panel

Halaman dengan daftar punya tab filter di atas daftar dengan jumlah di tiap tab; tab yang kosong disembunyikan. Website: jenis (PHP, Proxy, Statis, Kustom) serta Sistem dan Dijeda. Aplikasi: grup layanan, Tidak berjalan, Opsional. Database: mesin. Worker dan cron: status. Backup: umur. Docker: status container. Aktivitas: pintasan pencarian ke server (Gagal, Antre, Berjalan, Login, dan sejenisnya). Filter dan kolom cari bekerja bersamaan.
