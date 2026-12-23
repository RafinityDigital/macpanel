# Pasang ulang MacPanel

Bab ini untuk tiga keadaan: Mac baru, Mac yang sama setelah `lab uninstall`, dan Mac baru dengan backup lama. Pemasangan **tidak** sepenuhnya otomatis: panelnya ya, isi dan rahasianya tidak. Tabel berikut menyebut batasnya.

| Bagian | Dipasang `install.sh` | Dengan satu perintah | Anda sendiri | Ada di backup |
|---|---|---|---|---|
| Panel, nginx, sertifikat, `lab` | ya | | | kode dan conf nginx |
| Jadwal backup, rotasi log | ya | `lab setup agents` | | jadwal |
| PHP, Redis, Composer, Node, Python, Go | hanya dengan `--with recommended` | `lab setup stack` | | daftar paket, php.ini, pool |
| MariaDB, MySQL, PostgreSQL | satu, dengan `--with recommended` | `lab setup db <mesin>` | | dump semua database |
| Paket Homebrew lain | | `lab restore packages` | dari tap pihak ketiga | daftar paket |
| Situs | | **Pulihkan dari backup** di panel | | berkas (tanpa `node_modules`, `dist`, `.env`) |
| Kata sandi database, `.env` | | ikut dipulihkan dengan kunci `age` | simpan kuncinya | hanya bila kunci publik `age` diatur |
| Koneksi proxy | | | buka dengan kunci `age` | sama seperti di atas |
| Worker dan cron | | **Pulihkan dari backup**, atau `lab setup workers` setelah uninstall tingkat 2 | nyalakan setelah diperiksa | definisi dan skrip |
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
Situs, database, worker, dan cron dikembalikan dari panel. Yang Anda siapkan: panel, mesin database, dan versi PHP yang dipakai situs lama.
1. Ingin akun dan riwayat panel yang lama? Sebelum memasang, buat folder `~/.config/macminiops/panel` dan salin `panel.db` dari backup ke sana. Kalau tidak, lewati; akun baru dibuat di akhir pemasangan.
2. Pasang seperti Mac baru, dengan tumpukan umum: `./install.sh --yes --with recommended`. Bila `panel.db` lama dipakai, buat kunci 2FA baru: `~/MacPanel/server/panel/panel user 2fa on <nama>`.
3. Colokkan disk backup dan pasang `age` untuk membuka `.env`: `brew install age`. Siapkan kunci privat `age` yang Anda simpan di luar Mac lama.
4. Buka **Backup**, lalu **Pulihkan dari backup**. Pilih backupnya, tempel kunci, tekan **Periksa backup**. Panel memeriksa keutuhan setiap berkas dulu; backup yang rusak atau tidak lengkap ditolak dengan alasannya.
5. Centang situs, database, worker, dan cron yang diinginkan. Yang belum bisa dipilih menyebut sebabnya, misalnya PHP 8.2 belum terpasang, dengan tautan ke halaman pemasangannya. Bila backup tidak mencatat sebuah database milik situs mana, panel bertanya.
6. Tekan **Lihat rencana**, baca, lalu **Pulihkan**. Hasilnya tampil per situs: berhasil, perlu tindakan, atau gagal di langkah mana dan apa yang harus dilakukan. Satu situs yang gagal tidak menghentikan yang lain. Menjalankannya lagi melewati yang sudah selesai.
7. Buka tiap situs dan periksa. Setelah itu nyalakan worker dan cron satu per satu di **Worker dan cron**, tombol **Nyalakan**. Semuanya dipulihkan dalam keadaan mati supaya antrean dan email tidak langsung berjalan.
8. Tailscale: `lab tailscale install --apply`, `tailscale up`, lalu Sistem, tab DNS. IP-nya baru, jadi DNS untuk perangkat lain perlu disesuaikan.
9. Percayai sertifikat baru di setiap perangkat; CA lama sengaja tidak ada di backup.
10. Terakhir, pilih lokasi backup. Backup Mac lama di folder yang sama ikut dihitung dalam retensi, jadi pindahkan dulu bila ingin disimpan.

### Yang dilakukan panel saat memulihkan
- **Tidak menimpa.** Folder, alamat, database, worker, dan cron yang sudah ada di Mac ini dilewati, juga saat dijalankan ulang.
- **Kunci** hanya dipakai selama pemulihan. Tidak disimpan, tidak dicatat di log atau riwayat pekerjaan. Tanpa kunci, situs tetap dipulihkan tetapi tanpa `.env`, dan ditandai.
- **Database** dibuat bersama penggunanya sendiri, dengan kata sandi lama bila tersimpan. Bila tidak, kata sandi baru dibuat dan `.env` disesuaikan; hasilnya menyebutkan itu. Jadwal di dalam database (EVENT) ikut dimatikan.
- **Paket dan build** (Composer, npm, pnpm, uv, pip) menjalankan kode proyek sebagai pengguna Anda. Langkah ini bisa dimatikan. Migrasi database tidak pernah dijalankan.
- **Folder rumah atau akhiran domain yang berbeda** disesuaikan di `.env`, nginx, worker, dan cron. Nama variabel yang berubah disebut di hasil.
- **Alamat** memakai pengaturan nginx lama bila masih sah. Bila tidak, alamat didaftarkan dengan pengaturan standar dan itu disebut. Situs berkata sandi tidak pernah didaftarkan tanpa kata sandinya.

### Dari Terminal
```
lab restore list                             # backup di semua disk yang terpasang
lab restore check <folder> --key-stdin < kunci-age.txt
lab restore apply <folder> --sites all --dbs all --tasks all --key-stdin < kunci-age.txt         # rencana saja
lab restore apply <folder> --sites all --dbs all --tasks all --key-stdin --yes < kunci-age.txt
```

### Yang masih manual
- Paket Homebrew lain: `lab restore plan <folder>` membandingkan, `lab restore packages <folder> --yes` memasang versi terbarunya. Aplikasi Mac hanya ikut dengan `--casks`.
- php.ini, my.cnf, dan LaunchAgent lain ada di `config.tar.gz`. Bongkar ke folder terpisah, bandingkan, lalu salin yang Anda perlukan: `mkdir ~/lama && tar -xzf config.tar.gz -C ~/lama`.
- Koneksi proxy ada di arsip rahasia. Volume Docker tidak ada di backup.
- Backup yang dibuat MacPanel versi lama tidak memuat worker, cron, dan daftar paket. Halaman pemulihan menyebut apa yang kurang; sisanya tetap bisa dipulihkan.

## Yang belum terbukti
Pemasangan dari nol lulus di Mac bersih milik GitHub (pekerjaan `install`) pada 23 Desember 2026 dengan profil minimal. Profil recommended belum dicoba di sana. Pemulihan diuji otomatis di folder terpisah dengan `backup.sh`, `age`, MariaDB, nginx, dan PHP asli: folder rumah dan akhiran domain berbeda, satu situs PHP, satu aplikasi Node, database, worker, dan cron. Memuat satu database ke mesin yang sudah berisi diuji untuk MariaDB, MySQL, dan PostgreSQL. Belum pernah dicoba: pindah ke Mac fisik lain, dan situs yang dilayani Apache. Jalankan **Periksa backup** sesekali selagi Mac lama masih hidup, supaya kekurangan backup ketahuan sebelum dibutuhkan.
