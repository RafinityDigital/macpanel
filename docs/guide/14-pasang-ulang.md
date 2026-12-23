# Pasang ulang MacPanel

Bab ini untuk tiga keadaan: Mac baru, Mac yang sama setelah `lab uninstall`, dan Mac baru dengan backup lama. Pemasangan **tidak** sepenuhnya otomatis: panelnya ya, isi dan rahasianya tidak. Tabel berikut menyebut batasnya.

| Bagian | Dipasang `install.sh` | Dengan satu perintah | Anda sendiri | Ada di backup |
|---|---|---|---|---|
| Panel, nginx, sertifikat, `lab` | ya | | | kode dan conf nginx |
| Jadwal backup, rotasi log | ya | `lab setup agents` | | jadwal |
| PHP, Redis, Composer, Node, Python, Go | hanya dengan `--with recommended` | `lab setup stack` | | daftar paket, php.ini, pool |
| MariaDB, MySQL, PostgreSQL | satu, dengan `--with recommended` | `lab setup db <mesin>` | | dump semua database |
| Paket Homebrew lain | | `lab restore packages` | dari tap pihak ketiga | daftar paket |
| Situs | | | satu per satu | berkas (tanpa `node_modules`, `dist`, `.env`) |
| Kata sandi database, `.env`, koneksi proxy | | | buka dengan kunci `age` | hanya bila kunci publik `age` diatur |
| Worker dan cron | | `lab setup workers` (setelah uninstall tingkat 2) | dari backup | definisi dan skrip |
| Akun panel | | | buat baru, atau 2FA baru | `panel.db`, tanpa kunci 2FA |
| DNS `.lab`, kepercayaan sertifikat | berkasnya disiapkan | | perintah `sudo` yang dicetak | |
| Tailscale | | `lab tailscale install` | login | tidak |
| Docker | | `lab app install docker` | | dump PostgreSQL saja, **bukan volume** |
| Adminer, Uptime Kuma, resolver DNS lokal di port 5354 | | | pasang manual | berkas dan LaunchAgent |

## Mac baru
1. Pasang Command Line Tools: `xcode-select --install`, tunggu sampai selesai.
2. Pasang Homebrew dari `https://brew.sh`, lalu jalankan dua perintah "Next steps" yang dicetaknya supaya `brew` dikenal di Terminal.
3. Masuk ke GitHub, lalu ambil dan jalankan pemasang. Repo MacPanel privat: tanpa masuk dengan akun yang punya akses, GitHub menjawab "not found". Pada `gh auth login` pilih GitHub.com, HTTPS, dan masuk lewat browser. Siapkan kata sandi dan 2FA GitHub Anda di luar Mac lama.
```
brew install gh
gh auth login
gh repo clone RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run
./install.sh
```
4. Jawab `y` pada pertanyaan kedua bila ingin PHP, MariaDB, Redis, dan runtime sekalian. Pilihan tanpa pertanyaan: `./install.sh --yes --with recommended --php 8.4 --db pgsql`.
5. Pemasang diakhiri pemeriksaan. `OK` beres, `TODO` perlu Anda kerjakan (perintahnya tertulis di bawahnya), `FAIL` berarti panel belum bisa dipakai. Ulangi `./install.sh` kapan saja; yang sudah ada dilewati dan perubahan Anda tidak ditimpa.
6. Setelah baris TODO dikerjakan, periksa lagi dengan `lab setup check`.

## Mac yang sama setelah uninstall
**Tingkat 1** (panel saja): jalankan `./install.sh` dari `~/MacPanel/server/panel`. Situs, database, dan akun masih ada. Kunci 2FA di Keychain ikut terhapus saat uninstall, jadi kode lama tidak berlaku: jalankan `~/MacPanel/server/panel/panel user 2fa on <nama>` untuk kunci baru. Koneksi proxy, DNS terenkripsi, dan pengelola firewall dinyalakan lagi dari panel. Bila lokasi backup di disk eksternal, pilih lagi lokasinya supaya backup juga berjalan saat disk dicolok.

**Tingkat 2** (aplikasi dihentikan): sama seperti di atas, lalu nyalakan yang Anda perlukan. Datanya masih ada dan dipakai lagi, tidak dibuat ulang.
```
lab setup db mariadb            # begitu juga mysql, pgsql
lab service start php-8.4       # begitu juga redis, mailpit
lab app install docker          # hanya memasang lagi LaunchAgent-nya
lab setup workers               # worker dan cron yang disimpan saat uninstall
```
Blokir port dilepas di tingkat ini: pasang lagi di Sistem, tab Firewall dan port. Uptime Kuma dan Adminer tidak punya pemasang di panel; LaunchAgent Uptime Kuma ada di `config.tar.gz` pada backup.

**Tingkat 3** (semua dihapus): perlakukan seperti Mac baru dengan backup. Backup akhir ada di folder `macpanel-final-...` yang Anda pilih saat uninstall.

## Mac baru dengan backup lama
Urutannya penting: rahasia dulu, supaya database baru memakai kata sandi lama. Contoh memakai disk bernama `Disk`; isi `B` dengan folder backup terbaru Anda.
1. Ingin akun dan riwayat panel yang lama? Sebelum memasang, buat folder `~/.config/macminiops/panel` dan salin `panel.db` dari backup ke sana. Kalau tidak, lewati; akun baru dibuat di akhir pemasangan.
2. Pasang seperti Mac baru, tanpa tumpukan: `./install.sh --yes`. Bila `panel.db` lama dipakai, buat kunci 2FA baru: `~/MacPanel/server/panel/panel user 2fa on <nama>`.
3. Lihat apa yang akan dipulihkan. Perintah ini hanya membaca:
```
lab restore plan /Volumes/Disk/macmini-backup
B=/Volumes/Disk/macmini-backup/20260101-023000
```
4. Buka rahasia dengan kunci privat `age` yang Anda simpan di luar Mac lama. Tanpa kunci itu, atau bila rencana menyebut rahasia tidak ada, kata sandi dan `.env` harus dibuat ulang.
```
brew install age
age -d -i kunci-age.txt "$B/secrets.tar.gz.age" | tar -xzf - -k -C ~
```
5. Pasang paket yang belum ada. Versinya versi terbaru, bukan versi lama. Aplikasi Mac hanya ikut dengan `--casks`.
```
lab restore packages "$B"
lab restore packages "$B" --yes
```
6. Pulihkan database satu per satu. Dump ditolak bila mesinnya sudah berisi database. Kata sandi role PostgreSQL tidak ada di dump: jalankan `lab db passwd <nama> --engine pgsql` per proyek, lalu perbarui `.env`-nya.
```
lab setup db mariadb
lab restore db mariadb "$B" --yes
```
7. Pulihkan situs satu per satu. `-k` tidak menimpa berkas yang sudah ada. Folder `node_modules`, `.venv`, `.next`, dan `dist` tidak ikut backup: pasang paket dan build proyeknya lagi.
```
tar -xzf "$B/developer.tar.gz" -k -C ~ MacPanel/wwwroot/toko
lab site add toko ~/MacPanel/wwwroot/toko/public --php 8.4
```
8. Worker, cron, dan pengaturan (php.ini, my.cnf) ada di `config.tar.gz`. Bongkar ke folder terpisah, bandingkan, lalu salin yang Anda perlukan: `mkdir ~/lama && tar -xzf "$B/config.tar.gz" -C ~/lama`. Worker dan cron paling aman dibuat ulang dari panel.
9. Tailscale: `lab tailscale install --apply`, `tailscale up`, lalu Sistem, tab DNS. IP-nya baru, jadi DNS untuk perangkat lain perlu disesuaikan.
10. Percayai sertifikat baru di setiap perangkat; CA lama sengaja tidak ada di backup.
11. Terakhir, pilih lokasi backup. Backup Mac lama di folder yang sama ikut dihitung dalam retensi, jadi pindahkan dulu bila ingin disimpan.

## Yang belum terbukti
Pemasang diuji otomatis dengan Homebrew, launchd, Keychain, dan nginx tiruan, dan memuat dump diuji dengan database asli. Pemasangan nyata dari nol hanya terbukti di Mac yang bersih atau lewat pekerjaan `install` di GitHub Actions. Jalankan `lab restore plan` sesekali selagi Mac lama masih hidup, supaya kekurangan backup ketahuan sebelum dibutuhkan.
