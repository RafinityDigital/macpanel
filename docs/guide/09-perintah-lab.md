# Perintah lab

`lab` adalah perintah di Terminal yang dipakai panel di belakang layar. Anda juga dapat memakainya langsung. Semua perintah menolak argumen yang tidak valid, dan aman diulang.

## Perintah `macpanel`

`macpanel` dan `lab` adalah program yang sama. `macpanel` adalah nama resminya; `lab` nama lamanya, yang masih bekerja dan akan dihapus nanti. Semua contoh `lab` di panduan ini juga berjalan dengan `macpanel`.

```
macpanel                     # versi, panel hidup atau tidak, masalah yang ada, dan alamatnya
macpanel open [halaman]      # buka panel di browser, misalnya macpanel open backup
macpanel update              # tampilkan versi baru, tanya, lalu pasang; --check hanya memeriksa, --yes tanpa bertanya
macpanel restart             # jalankan ulang panel; situs dan database tidak tersentuh
macpanel logs [-f]           # log panel; -f terus menampilkan baris baru
macpanel version
macpanel help
```

- Bila panel mati, `macpanel` tetap menjawab, menyebut `macpanel restart`, dan keluar dengan kode 1.
- `macpanel restart` menunggu pekerjaan panel yang sedang berjalan, paling lama 10 menit.
- Bahasa perintah pendek ini mengikuti macOS. Untuk memilih sendiri: `MACPANEL_LANG=id` atau `MACPANEL_LANG=en`.
- Di dalam skrip tidak ada yang menunggu jawaban: `macpanel update` tanpa `--yes` hanya menampilkan versinya, lalu keluar dengan kode 1.
- Bila di Mac Anda sudah ada perintah `macpanel` dari program lain, pemasang tidak menimpanya dan menyebutkannya. Perintah milik MacPanel ada di `~/MacPanel/server/scripts/macpanel`.

## Berlaku untuk semua perintah

- Daftar lengkap perintah dan opsinya: `macpanel --help` dan `macpanel <perintah> --help`.
- Versi: `lab --version` menyebut versi kode di `~/MacPanel/server/panel`, dan `~/MacPanel/server/panel/panel version` versi program panelnya. Keduanya berbeda bila kode baru sudah diambil tetapi belum dipasang.
- Kode keluar: 0 berhasil, 1 gagal, 2 argumen salah, 3 sebagian berhasil (misalnya hanya sebagian paket yang diperbarui, atau ada database yang tidak ikut backup). Kode lain juga berarti gagal, dan pesannya menyebut sebabnya.
- Yang dibahas di bab lain: `lab proxy` di bab Aplikasi dan layanan; `lab warp`, `lab egress`, `lab tun`, `lab webrtc`, dan `lab doh` di bab Proxy dan Cloudflare WARP.
- Sebagian perintah di `--help` dipanggil LaunchAgent atau perintah lain dan tidak untuk dipakai langsung, misalnya `guard`, `tick`, `serve`, dan `lab apache site-add`.

## Uninstall

`lab uninstall` melepas MacPanel dan, bila diminta, aplikasi bundelnya. Tanpa `--apply` hanya mencetak rencana dan tidak mengubah apa pun, jadi selalu lihat rencananya dulu.

```
lab uninstall --level 1                      # rencana: panel saja
lab uninstall --level 2                      # rencana: + aplikasi dihentikan (paket dan data tetap)
lab uninstall --level 3 --backup-dir ~/Backups-macpanel   # rencana: semuanya
lab uninstall --level 1 --apply              # jalankan
```

- Rencana mencetak persis apa yang dilepas, lalu daftar "Tetap ada setelah tingkat ini". Tambahkan `--lang en` untuk mencetak rencana, pertanyaan, dan galatnya dalam bahasa Inggris; panel menambahkannya sendiri bila bahasanya Inggris.
- Jalankan sebagai pengguna biasa; `sudo` dipanggil per langkah dan meminta kata sandi Anda. Panel hanya menampilkan perintahnya (bagian bawah Pengaturan) dan tidak menjalankannya.
- Pelepasan ditolak selama ada perubahan firewall yang menunggu dipertahankan.
- Bila mode semua aplikasi (TUN) terpasang, langkah pertama di tingkat 1 sampai 3 Anda jalankan sendiri: `sudo /bin/bash /Library/MacPanelTun/remove.sh`. Selama `/Library/MacPanelTun` masih ada, tidak ada yang dilepas, supaya Mac tidak kehilangan internet.
- Tingkat 1 sampai 3 tidak pernah menyentuh Tailscale (lihat tingkat 4 dan `lab tailscale` di bawah), Homebrew sendiri, dan toolchain (mise, go, node, composer).

### Tingkat 1: panel saja
- **Dilepas**: LaunchAgent panel, aplikasi menu bar, situs `panel.lab` di nginx, proxy npm, backup harian, semua koneksi proxy (WARP, mihomo, `com.macminiops.proxy.*`), DNS terenkripsi, helper root firewall, kunci enkripsi panel di Keychain, serta cache dan log panel.
- **Tetap**: situs lain, database, aplikasi, worker, cron, logrotate, dan blokir port. Konfigurasi nginx, sertifikat, dan DNS `.lab` tidak dilepas, jadi situs tetap dilayani juga setelah nginx atau Mac dimulai ulang.
- **Pengaman**: pengaturan proxy dan DNS macOS dipulihkan dulu; bila masih mengarah ke MacPanel, prosesnya berhenti sebelum koneksinya dilepas. Bila nginx menolak konfigurasinya setelah situs panel dilepas, situs itu dikembalikan dan pelepasan berhenti. Salinan situs panel disimpan di `~/MacPanel/server/nginx/panel.conf.bak-<waktu>`.
- **Memasang panel lagi**: jalankan `./install.sh` dari `~/MacPanel/server/panel`. Konfigurasi nginx dan daftar perangkat yang boleh membuka panel dipakai lagi. Kunci enkripsi 2FA ikut dihapus, jadi untuk tiap akun yang memakai 2FA jalankan `~/MacPanel/server/panel/panel user 2fa on <nama>`.

### Tingkat 2: juga aplikasinya
Semua di tingkat 1, ditambah:

- nginx, PHP-FPM, database, Redis, Mailpit, Netdata, dnsmasq, Colima, 9router, Kuma, dan logrotate dihentikan dan tidak menyala lagi saat login. Paket dan datanya tetap ada. Bila dnsmasq dikunci, `/Library/MacPanelDNS` ikut dihapus.
- Worker dan cron dihentikan setelah definisinya disalin ke `~/MacPanel/server/saved-agents`.
- Tautan `nginx.conf` ke `~/MacPanel` dilepas dan bawaan Homebrew dipulihkan.
- Blokir port dilepas, jadi port yang tadinya diblokir terbuka lagi ke jaringan rumah.

### Tingkat 3: juga paket dan data
Semua di tingkat 2, lalu paket Homebrew bundel, data database, CA mkcert, `~/.config/macminiops`, dan `~/MacPanel` dihapus.

- Sebelum apa pun dihapus, backup akhir dibuat ke folder **di luar** `~/MacPanel` dan diverifikasi (hash dan keterbacaan arsip). Bila ruang kosong kurang atau verifikasinya gagal, tidak ada yang dihapus.
- Anda harus mengetik ulang nama mesin (atau `--confirm-host NAMA`); `--yes` tidak melewati konfirmasi ini.
- Database yang bukan dipasang MacPanel tidak ikut backup, jadi datanya tidak dihapus. Berkas Anda sendiri di `~/MacPanel` yang bukan buatan panel juga dibiarkan. Rencana menyebut keduanya.
- `cloudflared` dibiarkan bila Anda punya tunnel sendiri di luar MacPanel, misalnya untuk SSH.
- Alat Docker (`colima`, `docker`, `docker-compose`, `lima`) **tidak ikut** dihapus kecuali Anda menambahkan `--with-docker-tools` atau menjawab ya saat ditanya; Anda mungkin memakainya di luar panel.
- Folder backup akhir berisi `config.tar.gz` yang memuat kredensial; simpan dengan hati-hati (izin 0600).

## Menutup port dari jaringan rumah

`lab firewall` memakai firewall bawaan macOS (pf) untuk menolak sambungan masuk ke satu port dari perangkat lain di LAN. Layanannya tetap berjalan; yang ditutup hanya jalur masuknya.

```
lab firewall block 8080 --dry-run   # lihat langkahnya, tanpa mengubah apa pun
lab firewall block 8080             # tutup (loopback dan Tailscale tetap boleh)
lab firewall block 8080 --allow none  # tutup, hanya loopback yang boleh
lab firewall status                 # daftar port yang diblokir dan mana yang aktif di kernel
lab firewall verify                 # bukti aturan benar-benar aktif di kernel
lab firewall unblock 8080           # buka kembali
lab firewall install                # pasang helper SEKALI (sudo); sesudahnya tanpa sudo
lab firewall block 3000 --allow none --revert-after 60   # batalkan otomatis dalam 60 detik kecuali dikonfirmasi
lab firewall confirm                # tahan perubahan yang menunggu pengembalian otomatis
```

- **Pemasangan sekali**: `lab firewall install` meminta kata sandi `sudo` satu kali di Terminal Anda, lalu memasang helper kecil milik root. Sesudah itu `block`, `unblock`, dan tombol di panel tidak lagi butuh `sudo`. Dari panel, isi kata sandi login Mac di kartu firewall: panel meneruskannya lewat stdin ke perintah yang sama (hanya perintah itu), tanpa menyimpan atau mencatatnya; percobaan salah dibatasi 5 kali per 10 menit. Bila kartu itu menyebut versi helpernya lebih lama dari panel, pasang ulang dengan cara yang sama; aturan yang ada tetap dipakai.
- **Mencopot helper**: `lab firewall uninstall` (atau **Hapus helper dan semua aturan** di kartu yang sama) menghapus helper dan semua aturan tanpa `sudo`, jadi port yang diblokir terbuka lagi. Tanpa helper, `block` dan `unblock` tetap bisa dipakai di Terminal dan meminta `sudo` di tiap langkah.
- **Batas helper**: hanya mengubah daftar port (blokir dari LAN atau blokir total), tidak menerima perintah lain, dan hanya menjawab pengguna yang memasangnya. Panel sendiri tidak memegang hak root.
- **Perlindungan**: port 22 (SSH) tidak bisa diblokir. Port penting (53, 80, 443, 9100, 9101, 41641) hanya boleh diblokir dari LAN, bukan total. Blokir total lewat panel otomatis dibatalkan setelah 60 detik kecuali dikonfirmasi, supaya Anda tidak terkunci.
- Aturan dimuat ulang otomatis saat boot oleh LaunchDaemon. Saat boot, port ditutup lebih dulu lalu **menunggu Tailscale tanpa batas waktu**; begitu Tailscale siap, izin Tailscale dipasang otomatis. Perubahan daftar port langsung dimuat tanpa memulai ulang Mac.
- Konfigurasi pf yang ada dicadangkan (`.bak.<waktu>`) dan sintaks aturan diuji sebelum diganti.
- Menguji dari Mac ini lewat IP LAN tidak membuktikan port tertutup (sambungan lokal lewat loopback). Ujilah dari perangkat lain di jaringan yang sama.

## Website
```
lab site add <nama> <folder|port> [--php 8.4] [--wordpress] [--apache] [--build]
lab site new <nama> [--php 8.4] [--apache]   # folder baru berisi halaman contoh
lab site clone <nama> <url> [--branch main] [--php 8.4|none]   # dari repositori git
lab site folders                             # folder di wwwroot yang belum menjadi situs (JSON)
lab site list | remove <nama> [--delete-folder [--permanent]]
lab site replaced list                       # folder yang pernah dihapus bersama situsnya
lab site replaced restore|purge <id>         # kembalikan / hapus permanen
lab site enable|disable <nama>               # aktifkan / jeda
lab site cert <nama>                         # terbitkan ulang sertifikat
lab siteclone <asal> <tujuan> [--with-db]
lab appinstall laravel|wordpress <nama> [--php 8.4] [--db mariadb|mysql]
lab appinstall go|python|nextjs <nama> [--runtime <versi>] [--port <port>]
lab deploy info <nama>                       # langkah deploy yang tersedia untuk situs ini
lab deploy run <nama> <langkah,langkah>
lab deploy history <nama>                    # deploy sebelumnya; <- berarti masih bisa dibatalkan
lab deploy rollback <nama> <id>              # kode dan hasil build kembali ke sebelum deploy itu
lab deploy restore-db <nama> <id>            # database kembali ke isi sebelum migrasinya
lab deploy key [--create] [--site <nama>]    # kunci publik untuk ditempel di repositori privat
lab deploy host <host> [--accept SHA256:...] # sidik jari server git: lihat, lalu terima
lab deploy use-key <nama> deploy|account     # kunci yang dipakai git pull situs ini
lab laravel status <nama>                    # langkah penyiapan yang sudah dan belum (JSON)
lab laravel setup <nama> [--db mariadb|mysql|pgsql]
```

### WAF, halaman galat, dan mode perawatan
```
lab pages status [<situs>]
lab pages maintenance <situs> on|off [--note "Kembali pukul 10:00"]
lab pages set <situs> 403|404|502|503 < halaman.html   # halaman galat buatan sendiri
lab pages show|reset <situs> 404              # tampilkan / kembali ke bawaan
lab waf status [--json]                       # aturan tiap situs dan daftar blokir
lab waf install                               # pasang, atau perbarui setelah ada situs yang belum dijaga
lab waf site <nama> --mode log|block|off [--rate 10] [--login on|off]
lab waf ip block|allow|remove <ip atau rentang> [--site <nama>] [--note "..."]
lab waf rule add|remove ua|path|country --value <isi> [--only] [--site <nama>] [--note "..."]
```
`--mode` hanya mengatur permintaan yang mirip serangan; daftar blokir selalu berlaku. Tanpa `--site`, sebuah keputusan berlaku di semua situs, dan `remove` hanya mengeluarkan yang untuk semua situs. Keputusan dengan `--site` menang di situs itu dan dikeluarkan dengan `--site` yang sama.

### Apache (opsional, untuk `.htaccess`)

nginx tetap menjadi pintu depan (HTTPS dan pembatasan Tailscale). Situs bertipe Apache dilayani Apache di `127.0.0.1:8080`, yang tidak bisa dijangkau dari jaringan.

```
lab app install httpd              # pasang Apache dari Homebrew (belum menyala)
lab service start httpd            # nyalakan (stop | restart juga ada)
lab site add blog ~/MacPanel/wwwroot/blog --apache [--php 8.4]
lab apache sites                   # daftar vhost Apache
lab apache config                  # bangkitkan ulang config dan uji sintaks
```

Config Apache dibangkitkan oleh `lab` (jangan diedit tangan, akan ditimpa). `--apache` tidak digabung dengan `--wordpress` atau port proxy. Di panel: **Website > Tambah situs**, centang **Layani dengan Apache**.

## Akses publik
```
lab app install cloudflared        # pasang Cloudflare Tunnel (tanpa proses sendiri)
lab public on blog --ttl 120       # buka situs ke publik 120 menit (5-1440; 0 = tanpa batas), mencetak alamat acak
lab public ttl blog 480            # ubah batas waktunya, dihitung dari sekarang (0 = tanpa batas); alamat tetap
lab public resume                  # nyalakan lagi akses tanpa batas setelah Mac dimulai ulang (panel menjalankannya sendiri)
lab public https blog on           # pengunjung http dialihkan ke https (bawaan); off = http juga diizinkan
lab public status [--json]         # tunnel aktif dan sisa waktunya
lab public off blog                # tutup satu situs (atau: lab public off --all)
```
Listener loopback per situs dibuat di `nginx/public/public-NAMA.conf` (di luar `sites/`, jadi tidak tampil sebagai situs; `nginx.conf` ditambah satu baris include dengan cadangan) dan dihapus otomatis saat tunnel berhenti. Situs sistem, proxy ke layanan internal, dan situs Apache ditolak.

## Database
```
lab db list
lab db sizes                                  # ukuran tiap database per mesin (JSON, byte)
lab db create <nama> [--engine mariadb|mysql|pgsql]
lab db dump <nama> [--engine ...]
lab db restore <nama> [--engine ...] [--file <dump>]   # hanya ke database yang kosong
lab db drop <nama> [--engine ...]
lab db creds <nama> [--engine ...]            # kredensial user proyek (mencetak kata sandinya)
lab db passwd <nama> [--engine ...] [--password-stdin]   # ganti kata sandi user proyek
lab db user list <db> [--engine ...]
lab db user add <db> <user> --privs ro|rw|all [--engine ...] [--password-stdin]
lab db user passwd|remove <db> <user> [--engine ...]
lab db user privs <db> <user> --privs ro|rw|all [--engine ...]
lab db root-passwd --engine mariadb|mysql|pgsql [--password-stdin]
lab dbcfg get|set|slow mariadb|mysql|redis ...
lab redis info | scan [pola] | get <kunci> | del <kunci> [--db N]
lab redis password status|enable|disable
```
Kata sandi pilihan sendiri dibaca dari stdin (`--password-stdin`), tidak pernah lewat argumen. Tanpa itu, kata sandi acak dibuat dan dicetak sekali. Bawaan `--engine` adalah `mariadb`. Port: MariaDB 3306, MySQL 3307, PostgreSQL 5432.

### Pindah versi mesin
```
lab db active [<mesin>] [bin|formula|version]   # versi aktif tiap mesin database
lab db versions <mesin>                       # versi tersedia dan terpasang (JSON)
lab db install <mesin> <versi>                # pasang formula tujuan saja, tanpa mengganti apa pun
lab db rehearse <mesin> <versi> [--json]      # latihan pada salinan data; data asli hanya dibaca
lab db upgrade <mesin> <versi> [--rehearse-only] [--yes]   # alur yang dipakai panel: pasang, latih, lalu ganti
lab db switch <mesin> <versi> [--dry-run] [--yes]   # hentikan penulisan, salin, verifikasi, tukar layanan; gagal = kembali otomatis
lab db recover [<mesin>] [--yes]              # diagnosis, atau pemulihan (--yes) bila pindah versi terhenti di tengah jalan
```

## Versi PHP CLI
```
lab php shims                       # pasang pemilih versi php (blok PATH di ~/.zshrc, dengan cadangan)
lab php default [8.3]               # tampilkan atau atur default global CLI
lab php which [folder]              # versi yang terpakai di folder dan alasannya
lab php status [--json]             # default, shim, dan versi web per situs
```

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
lab domain rollback          # batalkan migrasi yang belum selesai; yang diubah selama transisi dipertahankan
```

Akhiran disimpan di `server/tld` (di bawah folder utama). Selama transisi nama lama ada di `server/tld-old`. Cadangan tiap langkah ada di `backup/domain-<waktu>-set|finish` (izin 0700). `set` mengubah nginx, sertifikat mkcert, konfigurasi dnsmasq, `/etc/resolver/<akhiran>`, dan origin panel; kegagalan di tengah jalan memulihkan semuanya. `sudo` hanya untuk dnsmasq dan `/etc/resolver`; dari panel, kata sandi dikirim lewat stdin.

## Berkas dnsmasq (`lab dns`)

```
lab dns status               # JSON: terkunci atau belum, apa yang dijawab, perlu diperbarui atau tidak (hanya membaca)
lab dns lock --dry-run       # tampilkan yang akan dijawab tanpa mengubah apa pun
lab dns lock                 # kunci, atau perbarui bila sudah terkunci (butuh sudo)
lab dns lock --tailnet       # jawab juga perangkat Tailscale; --local kembali ke Mac ini saja
lab dns unlock               # kembali ke layanan dan berkas Homebrew (butuh sudo)
lab dns script install       # cetak skrip yang dijalankan dengan sudo, tanpa menjalankannya
```

dnsmasq berjalan sebagai root. `lab dns lock` menyalin programnya dari Homebrew ke `/Library/MacPanelDNS`, menulis konfigurasinya sendiri dari akhiran, alamat, dan terusan yang sedang dipakai, lalu mengganti layanan Homebrew. Pada Mac baru ia juga menulis `/etc/resolver/<akhiran>`. Nama lokal, dan nama internet bila DNS terenkripsi menyala, tidak terjawab beberapa detik; bila jawabannya tidak kembali, semuanya dipulihkan. Bila konfigurasi Anda memuat pilihan yang tidak dikenal MacPanel, barisnya disebut dan tidak ada yang diubah.

Sesudah terkunci, menyunting berkas di folder Homebrew atau menjalankan `brew upgrade dnsmasq` tidak mengubah yang berjalan: jalankan `lab dns lock` lagi untuk memperbarui salinannya. Lakukan juga setelah alamat Tailscale Mac ini berubah. `lab domain` dan `lab doh` menulis lewat skrip yang sama dan tetap meminta kata sandi satu kali.

## Worker dan cron

Pengganti Supervisor dan crontab, dijalankan launchd (berjalan setelah Anda login di Mac).

```
lab worker add <nama> --type php|node|python|cmd --dir <folder> --cmd "<perintah>" [--php 8.4] [--procs 2] [--env KUNCI=nilai]
lab worker add <nama> --type shell --dir <folder> --script-stdin     # isi skrip dibaca dari stdin
lab job add <nama> ... <salah satu jadwal>
lab job add <nama> --type url --url https://situs.lab/schedule/run --cron @hourly
lab worker|job list | status | restart | remove | logs
lab worker|job runs <nama> [--json]                                 # riwayat: kapan jalan, berapa lama, dan hasilnya
lab worker|job disable | enable <nama>                              # jeda (tetap mati sesudah Mac dimulai ulang) | nyalakan lagi, juga hasil pemulihan
lab worker|job edit <nama> [pilihan yang sama dengan add]           # hanya yang disebut yang berubah; versi lama kembali bila yang baru gagal
lab worker|job show <nama>                                          # isi tugas (JSON); dari variabel lingkungan hanya namanya
```

Tanpa `--php`, tugas PHP baru memakai versi PHP situs pemilik foldernya. Di luar folder situs dipakai PHP bawaan Homebrew. Tugas yang sudah ada tidak berubah.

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
- Ekspresi yang menghasilkan lebih dari 500 entri jadwal ditolak; kurangi menit atau jamnya.

Zona waktu mengikuti Mac. Daftar `lab job list` memisahkan jadwal dan perintah dengan tab.

**Saran untuk proyek Laravel**

```
lab laravel queue show|retry|forget <situs> [id ...]   # job gagal dan error terakhir (JSON) | antrekan lagi | hapus dari daftar; tanpa id = semua
lab laravel detect      # JSON: proyek Laravel di nginx dan saran scheduler/worker (hanya membaca)
```

Di menu **Worker dan cron**, kartu **Proyek Laravel** memakai hasil perintah ini. Proyek dikenali dari situs nginx yang `root`-nya folder `public/` di bawah `~/MacPanel/wwwroot` dan punya `artisan`. Saran dibuat dari isi proyek, bukan tebakan:

| Bagian | Disarankan bila | Tidak perlu bila |
|---|---|---|
| Scheduler (cron `php artisan schedule:run` tiap menit) | Kode punya tugas terjadwal (`$schedule->command(...)` di `app/Console/Kernel.php` atau `Schedule::command(...)` di `routes/console.php`; baris yang dikomentari tidak dihitung) dan belum ada cron job-nya | Tidak ada tugas terjadwal |
| Worker queue (`php artisan queue:work`, atau `horizon` bila `laravel/horizon` terpasang) | `QUEUE_CONNECTION` bukan `sync`/`null` **dan** ada kode yang mengirim job (`ShouldQueue`, `dispatch`) | `QUEUE_CONNECTION=sync` (job jalan langsung di request), atau tidak ada kode yang mengirim job |

Bila kode mengirim job tetapi `.env` tidak punya `QUEUE_CONNECTION`, statusnya **Periksa**. Dari `.env` hanya nilai `QUEUE_CONNECTION` yang dibaca. Tombol **Buat scheduler** / **Buat worker** membuka dialog yang menampilkan nama, folder, perintah, dan jadwal sebelum dibuat (memakai `lab job add` / `lab worker add` yang sama); **Buat manual** tersedia juga untuk yang tidak disarankan. Tidak ada yang dibuat otomatis.

## Docker
```
lab docker status|overview|stats
lab docker container start|stop|restart|remove|logs <nama>
lab docker image pull|remove <ref> | prune
lab docker compose list | up|down|ps|logs <proyek>
lab docker app list                           # katalog aplikasi dan statusnya (JSON)
lab docker app versions <id>                  # versi yang bisa dipilih
lab docker app inspect <id>                   # tinjau image, port, volume, nama variabel .env sebelum memasang
lab docker app install <id> --ref <versi> [--accept-unverified]   # bendera wajib untuk aplikasi dari sumber luar
lab docker app remove <id> [--delete-data --yes]   # data disimpan kecuali --delete-data
lab docker app source list|add <url>|sync <id>|remove <id>   # sumber katalog tambahan dari repo Git
lab docker location status|move <internal|/Volumes/nama>|forget-backup   # lokasi data Docker; lokasi lama jadi cadangan
lab service autostart docker on|off|status    # naik sendiri saat login; tidak menyalakan atau mematikan sekarang
```

## Layanan dan aplikasi
```
lab service list
lab service start|stop|restart|logs <nama>   # stop: tetap mati juga setelah Mac dimulai ulang; restart tidak menyalakan yang di-stop
lab app list                                 # aplikasi opsional dan statusnya
lab app install|remove <nama>
lab nginx test | reload
```

## Pasang ulang dan pulihkan
```
lab setup check [--json]                     # periksa tiap bagian; kode keluar 1 bila panel tidak bisa dipakai
lab setup agents | certs | workers           # jadwal backup dan rotasi log | sertifikat yang hilang | worker yang disimpan uninstall tingkat 2
lab setup upgrade                            # terapkan perubahan rilis di luar panel (nginx, jadwal); aman diulang, dijalankan sendiri oleh ./install.sh
lab setup plan mariadb|mysql|pgsql|redis|mise [--json]   # sebelum memasang: besar unduhan, ruang, port, dan yang menghalangi; hanya membaca
lab setup db mariadb|mysql|pgsql             # pasang satu database di loopback; data yang ada tidak ditimpa, dan mengulang yang gagal melanjutkannya
lab setup redis | mise                       # pasang Redis dan jalankan di loopback | pasang mise (versi Node, Go, Python, pnpm)
lab setup stack [--php 8.4,8.5] [--db ...] [--yes]   # PHP, database, Redis, Composer, runtime; tanpa --yes hanya rencana
lab restore plan [backup] [--json]           # bandingkan backup dengan Mac ini (hanya baca)
lab restore packages [backup] [--casks] [--yes]      # pasang paket dari manifest
lab restore db <mesin> [backup] [--yes]      # muat dump, hanya ke mesin yang masih kosong
lab restore list | check | show [backup]     # backup di semua disk | periksa keutuhan dan baca isinya | isi dan hasil (JSON)
lab restore apply [backup] --sites ... --dbs ... --tasks ... [--key-stdin] [--no-build] [--yes]   # pulihkan yang dipilih; tanpa --yes hanya rencana
lab restore apply [backup] --sites toko --dbs mariadb:toko --replace toko,mariadb:toko --yes      # ganti yang sudah ada; versi sekarang disimpan dulu
lab restore drill [backup] [--every N]       # uji pulih ke tempat sementara; --every: jarak uji otomatis dalam hari, 0 = mati
lab restore undo | forget <id>               # tukar kembali dengan versi yang disimpan | hapus versi itu (id dari `lab restore list`)
```
Tambahkan `--lang en` untuk keluaran bahasa Inggris. Langkah lengkapnya ada di bab Pasang ulang.

## Backup dan pembaruan
```
lab backup run | list | prune | delete | ls | extract
lab backup config get|set                    # jadwal dan retensi
lab backup extras info|db|restore [--days N] [--dry-run]   # dump dan hasil ekstrak lama: ukurannya, atau hapus yang lebih tua dari N hari
lab backup loc list|set|move|forget           # lokasi backup tunggal (internal atau /Volumes/<disk>), pindahkan backup lama
lab backup folders list|add|remove [folder]   # folder tambahan di setiap backup, mis. ~/Documents/kerja
lab repos list|scan|mute|unmute              # repo git dengan commit atau perubahan yang belum terkirim (tanpa jaringan)
lab backup dest status|set|clear|install-age  # tujuan offsite (--dir /Volumes/<disk>/...), kunci publik age (--age-recipient age1..., kosong = matikan), dan memasang age
lab audit list|scan|auto on|off              # celah yang sudah diumumkan di paket composer, npm, dan pnpm proyek; scan butuh internet
lab audit mute|unmute <proyek>               # berhenti atau mulai lagi mengingatkan satu proyek
lab support list                             # sampai kapan versi yang terpasang mendapat perbaikan keamanan (tanpa jaringan)
lab update check [--json]                    # dikelompokkan: runtime, layanan, aplikasi, alat, pustaka, panel
lab update plan <target> [--json]            # rencana (hanya baca): diminta, dependent yang ikut naik, pin dilepas sementara, layanan di-restart, yang dilewati
lab update apply <paket> [--allow-pinned] [--allow-major] [--no-backup] [--dry-run]   # target: formula, mise:<alat>, npm:<aplikasi>, docker:<id>, lib:all; --allow-major untuk npm dan Docker (data disalin), alat CLI, dan pustaka yang dilewati hanya karena mayor; kode keluar 3 = sebagian berhasil
lab update auto status|preview [--json]      # pembaruan otomatis: keadaan, atau penilaian aman/tidak tiap pembaruan sekarang (hanya baca)
lab update auto on|off|set [--mode install|notify] [--every weekly|daily] [--day sun..sat] [--time JJ:MM]   # bawaan mati; on memasang LaunchAgent, off menghapusnya
lab update auto ack                          # lanjutkan setelah kegagalan
lab update inventory [--json]                # semua paket Homebrew terpasang: jenis, pin, dipakai oleh, usang, boleh dihapus/alasan terkunci (hanya baca)
lab pkg remove <nama> [--cask] [--json]      # rencana hapus satu alat CLI atau aplikasi Mac: ukuran, pustaka yatim, baris Brewfile (hanya baca)
lab pkg remove <nama> [--cask] --yes         # jalankan: cek diulang, brew uninstall tanpa --force/--zap, lalu baris Brewfile dihapus (cadangan .bak-<waktu>)
lab pkg autoremove [--json]                  # pratinjau pustaka tak terpakai (brew autoremove --dry-run) beserta ukuran
lab pkg autoremove --yes --expect <kode>     # jalankan; ditolak bila daftar berubah atau berisi paket yang dipakai MacPanel
lab update panel                             # versi MacPanel dan hasil pembaruan terakhir; memasang: lab update apply panel
lab update apply newver:mise:<alat>@<seri>   # pasang seri baru berdampingan (node@28, python@3.15); default tidak berubah
lab update apply newver:php:<seri>           # PHP seri baru (mis. 8.7): seri lama dilepas ke php@X.Y, semua FPM berdampingan
lab update pin <formula> [--off]             # tahan formula Homebrew (mis. composer) agar tidak ikut naik versi mayor
lab php rotate [--dry-run]                   # lepas seri PHP lama dari formula php ke php@X.Y (berdampingan)
```
Perintah yang memasang, memperbarui, atau menghapus paket memakai satu kunci bersama, termasuk `lab ext` dan penggantian versi database. Selama salah satunya berjalan, yang lain ditolak dengan pesan; ulangi setelah selesai.

## Sistem
```
lab sys folder [folder]                      # isi satu folder: ukuran tiap bagian dan kapan terakhir dipakai (JSON)
lab sys procs [--all] | disk | volumes | exposure | security | docker | dns | stats | kill | hw | ssd | net [--dns-name nama]
```

## Ruang disk dan memori (`lab clean`, `lab mem`)

Tersedia juga di panel: **Sistem > Ruang disk** dan **Sistem > Memori**. Semua perintah `lab clean` yang menghapus atau memindahkan mengikuti aturan yang sama:

- Tanpa `--apply` hanya pratinjau. Tidak ada yang memakai `sudo`.
- Yang diterima hanya **id** dari `scan`, bukan jalur. Sasarannya dicek ulang tepat sebelum dihapus atau dipindahkan. Symlink hanya dihapus tautannya, bukan targetnya.
- Yang tidak bisa dipastikan aman dilewati dan alasannya disebut, misalnya karena aplikasinya sedang berjalan atau daftar proses tidak terbaca. Folder yang ditolak macOS dilaporkan, bukan dianggap kosong.
- Installer, aplikasi, dan berkas jadwal dipindahkan ke **Tempat Sampah**, bukan dihapus permanen. "Put Back" di Finder tidak tersedia; kembalikan dengan menyeretnya dari sana.
- Di panel, menghapus meminta verifikasi ulang kata sandi (sebagian juga kata konfirmasi) dan tercatat di Aktivitas. Token API tidak bisa memicu penghapusan.

### Cache
- `lab clean scan`: mengukur lokasi yang dikenal, ditambah subfolder langsung `~/Library/Caches` dan `~/.cache` yang ditemukan otomatis, lalu menyimpan hasilnya. Hanya membaca. Ukuran yang tidak terbaca ditandai "sebagian", tidak ditebak.
- `lab clean last`: menampilkan hasil analisis terakhir.
- `lab clean run <id> [<id> ...] [--apply]`: membersihkan entri. Tingkat Hati-hati juga butuh `--confirm-careful`, dan cache kelas Tinjau butuh `--confirm-review`. Kelas Terkunci (cache sistem Apple, aplikasinya sedang berjalan, tidak terbaca penuh) tidak pernah dihapus.
- `lab clean whitelist list|add <id>|remove <id>`: daftar **perlindungan**. Entri yang dilindungi tidak pernah dibersihkan, walau disebut langsung di `lab clean run`. Di panel: tombol **Lindungi** di tiap baris. Bila berkas daftarnya (`~/.config/macminiops/clean-whitelist.json`) rusak, pembersihan berhenti; perbaiki atau hapus berkas itu.
- `lab clean history [--limit N]`: 200 pembersihan terakhir beserta total ruang yang dibebaskan. Yang disimpan hanya id, ukuran, dan alasan dilewati, bukan jalur berkas. Di panel: kartu **Riwayat pembersihan**.

| Tingkat | Isi | Perlakuan |
|---|---|---|
| Aman | cache yang dibuat ulang otomatis (Go, Homebrew, npm, pnpm, pip/uv, Composer, node-gyp, golangci-lint, Chrome, Puppeteer, cache proxy npm), versi lama paket Homebrew, image Docker yatim dan cache build di atas 7 hari, Tempat Sampah, log lama berputar | bisa dipilih langsung; yang dihapus isinya, foldernya tetap ada |
| Hati-hati | folder sekali pakai di `backup/`; semua cache build Docker (build berikutnya lebih lambat); cache image Colima (dipakai untuk membuat ulang disk boot VM; Colima tidak mengunduhnya ulang sendiri) | satu per satu; di panel nama folder harus diketik ulang |
| Hanya ditampilkan | Dokumen, situs, data database, backup rutin, data Docker, Aplikasi | tidak pernah dihapus |

Entri Docker hanya bisa diukur dan dibersihkan selagi Docker menyala.

### Installer lama
`lab clean installers scan` dan `lab clean installers trash <id> [<id> ...] [--apply]`: installer (`.dmg`, `.pkg`, `.mpkg`, `.iso`, `.xip`) di `~/Downloads` dan `~/Desktop` (satu tingkat subfolder). Berkas tersembunyi dan yang diubah kurang dari 10 menit lalu tidak ikut. Di panel: kartu **Installer lama**.

### Aplikasi
`lab clean apps scan|last` dan `lab clean apps remove <id> [<id> ...] [--apply]`: aplikasi milik Anda di `/Applications` dan `~/Applications`, paling banyak 10 sekaligus. Di panel: kartu **Aplikasi**.

- **Ikut dipindahkan**: sisa aplikasi itu di `Library/Caches`, `Library/Saved Application State`, `Library/HTTPStorages`, dan `Library/WebKit`.
- **Dipertahankan** dan hanya dilaporkan: `Application Support`, `Preferences`, `Containers`, dan LaunchAgent berlabel sama.
- **Tidak bisa dipilih**: yang butuh admin (misalnya dari App Store), dipasang lewat Homebrew (hapus di **Sistem > Paket**, supaya catatan Homebrew ikut terhapus), dilindungi (`com.apple.*` serta aplikasi akses jarak jauh dan jaringan, misalnya Tailscale dan Cloudflare), sedang berjalan, atau tidak bisa diperiksa.

### Jadwal yang programnya hilang
`lab clean agents scan` dan `lab clean agents disable|trash <id> [<id> ...] [--apply]`: LaunchAgent di `~/Library/LaunchAgents` yang programnya sudah tidak ada, sehingga gagal setiap kali waktunya tiba. Di panel: kartu **Jadwal otomatis (LaunchAgent)**.

- `disable` menghentikan jadwalnya dan mengganti nama berkasnya menjadi `.plist.disabled`. Untuk mengaktifkannya lagi, kembalikan namanya lalu login ulang.
- `trash` menghentikannya lalu memindahkan berkasnya ke Tempat Sampah.
- Label `com.macminiops.*` dan `com.apple.*` dilindungi. Jadwal yang programnya tidak bisa dipastikan tidak pernah disentuh.

### Dependensi proyek
`lab clean purge scan|last` dan `lab clean purge run <id> [<id> ...] [--apply]` menghapus `node_modules` dan `vendor` milik proyek yang tidak aktif. Keduanya bisa dipasang ulang dari lockfile (`npm install`, `composer install`). Penghapusannya **permanen**, tetapi berkas proyek dan lockfile tidak disentuh. Di panel: kartu **Dependensi proyek**.

Pencarian dimulai dari folder rumah (kedalaman 6, paling lama 60 detik). `~/Library`, folder tersembunyi, `~/MacPanel`, symlink, dan disk lain dilewati. Sebuah folder hanya bisa dihapus bila semua syarat ini terpenuhi:

- proyeknya punya lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock(b)`, atau `composer.lock`);
- **tidak dilayani nginx**, termasuk oleh situs yang dimatikan. Bila konfigurasi nginx tidak terbaca, semuanya dianggap dilayani;
- **tidak dipakai proses**: tidak ada proses yang folder kerjanya di dalam proyek. Bila daftar proses tidak terbaca, semuanya dianggap dipakai;
- **tidak aktif 30 hari**: tidak ada perubahan pada folder proyek, isi tingkat atasnya, lockfile, atau `.git`. Perubahan di dalam `node_modules` dan `vendor` tidak dihitung.

### Pemeliharaan
`lab clean optimize scan` dan `lab clean optimize run <id> [<id> ...] [--apply]` menjalankan dua tugas. Di panel: kartu **Pemeliharaan**.

- `op:saved-state`: menghapus folder `*.savedState` di `~/Library/Saved Application State` yang tidak berubah 30 hari atau lebih.
- `op:ql-cache`: mengosongkan cache thumbnail Quick Look. Ukuran yang dilaporkan adalah selisih nyata sebelum dan sesudah, termasuk 0.

Tugas yang butuh `sudo` atau memutus jaringan (flush DNS atau routing, reindex Spotlight, font cache) sengaja tidak ada.

### File besar dan disk eksternal
- `lab clean large scan` dan `lab clean large last`: 50 berkas terbesar (200 MB ke atas) di folder rumah, paling lama 60 detik. Hanya membaca. Ukurannya adalah ruang yang benar-benar terpakai di disk. `~/Library`, Tempat Sampah, symlink, dan disk lain dilewati. Bila waktunya habis, hasilnya ditandai tidak lengkap. Di panel: kartu **File besar**. Nama yang memuat hash panjang (misalnya di `.git/objects/pack`) disamarkan di sana dan tidak punya tombol salin; cari berkas itu di Finder berdasarkan ukurannya.
- `lab sys vol scan /Volumes/<nama>` dan `lab sys vol last`: pemakaian tiap folder di akar satu disk eksternal yang terpasang dan berkas 200 MB ke atas, paling lama 180 detik. Hanya membaca.
- `lab sys drive list`: disk eksternal yang tercolok beserta volumenya, terpasang atau belum, dan disk image yang terpasang di `/Volumes` (JSON).
- `lab sys drive check <id> [--eject]`: apakah volume (atau seluruh disk fisiknya) aman dilepas: Docker yang berjalan, backup yang berjalan, berkas yang terbuka (JSON).
- `lab sys drive mount <id>`, `lab sys drive unmount <id> [--force]`, `lab sys drive eject <id> [--force]`: pasang, lepas (disk tetap tercolok), atau keluarkan disk fisiknya. `<id>` adalah pengenal volume seperti `disk5s1`; disk internal ditolak. `--dry-run` hanya menampilkan perintahnya. `--force` hanya melewati berkas yang masih terbuka, tidak pernah Docker atau backup yang berjalan.

### Memori
- `lab mem top`: ringkasan memori, pemakai terbesar per layanan, dan saran penghematan. Sarannya hanya menyebut layanan opsional yang berjalan dan versi PHP-FPM yang tidak dipakai nginx.
- `lab mem swap`: swap terpakai dan total, RAM bebas, tekanan memori menurut macOS, dan sampai 8 proses yang memegang memori terkompresi atau swap terbesar beserta jenisnya. Hanya membaca (JSON).

macOS memakai RAM kosong sebagai cache berkas, jadi angka "terpakai" yang tinggi belum berarti masalah. Lihat **tekanan memori** dan swap.

## Tailscale (`lab tailscale`, `lab uninstall --level 4`)

Dari luar rumah, panel dan SSH dijangkau lewat Tailscale, jadi Tailscale diperlakukan terpisah dari tingkat 1-3.

- `lab tailscale status`: terpasang atau tidak, daemon sistem, dan status Tailscale. Hanya membaca.
- `lab tailscale devices`: perangkat di Tailscale Anda (nama, OS, IP Tailscale, online) sebagai JSON. Hanya membaca; dipakai panel untuk memberi nama pada IP sesi dan untuk daftar perangkat yang boleh membuka panel.
- `lab tailscale install`: rencana pemasangan (paket Homebrew + daemon sistem yang hidup sejak boot). Tambahkan `--apply` untuk menjalankan. Langkah `sudo` dipanggil per langkah dengan perintah tetap. Login ke Tailscale (`tailscale up`) membuka browser dan **harus Anda lakukan sendiri**; tidak pernah dijalankan otomatis.
- `lab tailscale start|stop|restart --apply`: menjalankan, menghentikan, atau memulai ulang daemon (layanan sistem, butuh sudo). `lab tailscale down --apply`: keluar dari Tailscale tanpa menghentikan daemon. Tanpa `--apply` hanya rencana. `stop` dan `down` memutus akses jarak jauh, jadi menolak berjalan dari sesi SSH yang lewat Tailscale kecuali dengan `--allow-remote-cut`.
- Bila Tailscale dipasang sebagai aplikasi (Tailscale.app), perintah yang mengubahnya ditolak: login, sambungan, dan nyala otomatisnya diatur di aplikasi itu.
- `lab uninstall --level 4`: melepas **hanya** Tailscale (hentikan daemon, hapus paket). Panel, situs, database, backup, dan `/etc/resolver` tidak diubah. Tanpa `--apply` hanya rencana.

Pengaman tingkat 4: akses jarak jauh berakhir setelahnya, jadi perintah menolak berjalan dari sesi SSH yang masuk lewat Tailscale (sesi akan putus di tengah jalan) kecuali `--allow-remote-cut`, dan meminta Anda mengetik ulang nama mesin. Perangkat tetap tercatat di admin console Tailscale sampai Anda menghapusnya di sana. Versi aplikasi (bukan Homebrew) dilepas lewat Finder.
