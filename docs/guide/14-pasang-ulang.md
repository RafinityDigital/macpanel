# Pasang ulang MacPanel

Bab ini untuk tiga keadaan: Mac baru, Mac yang sama setelah `macpanel uninstall`, dan Mac baru dengan backup lama. Pemasangan **tidak** sepenuhnya otomatis: panelnya ya, isi dan rahasianya tidak. Tabel berikut menyebut batasnya.

MacPanel hanya berjalan di Mac dengan Apple Silicon (M1 atau lebih baru). Siapkan ponsel dengan aplikasi autentikator: pemasang menawarkan membuat akun admin (kata sandi minimal 12 karakter), lalu menampilkan kode QR 2FA dan 10 recovery code satu kali. Pertanyaan keduanya menawarkan PHP, database, Redis, dan runtime. Bila Anda menjawab `N`, panelnya tetap jalan, tetapi situs PHP dan database baru bisa dibuat setelah Anda menjalankan `macpanel setup stack`.

| Bagian | Dipasang `install.sh` | Dengan satu perintah | Anda sendiri | Ada di backup |
|---|---|---|---|---|
| Panel, nginx, sertifikat, `macpanel` | ya | | | kode dan conf nginx |
| Jadwal backup, rotasi log | ya | `macpanel setup agents` | | jadwal |
| PHP, Redis, Composer, Node, Python, Go | hanya dengan `--with recommended` | `macpanel setup stack` | | daftar paket, php.ini, pool |
| MariaDB, MySQL, PostgreSQL | satu, dengan `--with recommended` | `macpanel setup db <mesin>` | | dump semua database |
| Paket Homebrew lain | | `macpanel restore packages` | dari tap pihak ketiga | daftar paket |
| Situs | | **Pulihkan dari backup** di panel | | berkas (tanpa `node_modules`, `dist`, `.env`) |
| Kata sandi database, `.env` | | ikut dipulihkan dengan kunci `age` | simpan kuncinya | hanya bila kunci publik `age` diatur |
| Kunci deploy Git | | | buat lagi di tab **Deploy** situsnya, lalu tempel di repositori | tidak |
| Akun VPN di tab Proxy | | | tempel lagi, atau buka dengan kunci `age` | hanya bila kunci publik `age` diatur |
| Cloudflare WARP, Semua aplikasi | | | dari tab Proxy, lihat "Tab Proxy" di bawah | tidak |
| Worker dan cron | | **Pulihkan dari backup**, atau `macpanel setup workers` setelah uninstall tingkat 2 | nyalakan setelah diperiksa | definisi dan skrip |
| Akun panel | | | buat baru, atau 2FA baru | `panel.db`, tanpa kunci 2FA |
| DNS `.lab`, kepercayaan sertifikat | berkasnya disiapkan | | perintah `sudo` yang dicetak | |
| Tailscale | | `macpanel tailscale install` | login | tidak |
| Docker | | `macpanel app install docker` | | dump PostgreSQL saja, **bukan volume** |
| Adminer, Uptime Kuma, resolver DNS lokal di port 5354 | | | pasang manual | berkas dan LaunchAgent |

## Mac baru
1. Buka Terminal dan tempel baris di bawah daftar ini. Baris itu memeriksa Mac, mengunduh MacPanel ke `~/MacPanel/server/panel`, lalu menjalankan pemasangnya. Panelnya sendiri diunduh siap pakai dari halaman rilis, jadi Go, Node, dan pnpm tidak diperlukan.
2. Bila Homebrew belum ada, Anda ditanya apakah ingin memasangnya. Jawab `y`: pemasang resminya meminta kata sandi Mac sendiri dan sekaligus memasang Command Line Tools. Sesudah itu jalankan perintah "Next steps" yang dicetaknya supaya `brew` dan `macpanel` dikenal di Terminal.
3. Pemasang menampilkan rencananya. Tidak ada yang dipasang sebelum Anda menjawab `y`.
4. Jawab `y` pada pertanyaan kedua bila ingin PHP, MariaDB, Redis, dan runtime sekalian. Tanpa pertanyaan: tambahkan ` -- --yes --with recommended --php 8.4 --db pgsql` di akhir baris. Homebrew tetap ditanyakan.
5. Pemasang berbahasa Inggris dan diakhiri pemeriksaan. `OK` beres, `TODO` perlu Anda kerjakan (perintahnya tertulis di bawahnya), `FAIL` berarti panel belum bisa dipakai. Ulangi `./install.sh` kapan saja; yang sudah ada dilewati dan perubahan Anda tidak ditimpa.
6. Baris TODO juga tampil di panel: kartu **Mulai di sini** di **Ringkasan**, dan lengkapnya di **Pengaturan**, kartu **Kesehatan pemasangan**. Setelah dikerjakan, periksa lagi di sana atau dengan `macpanel setup check`. Keluarannya berbahasa Indonesia: `ANDA` sama dengan `TODO`, dan `GAGAL` sama dengan `FAIL`.

Baris untuk langkah 1:
```
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"
```
Bila unduhan terputus di tengah, tempel baris yang sama lagi. Bila MacPanel sudah terpasang, baris itu tidak mengubah apa pun dan menunjukkan halaman Pembaruan.

### Langkah demi langkah, atau dirakit di Mac ini
Bila Homebrew dan Command Line Tools (`xcode-select --install`) sudah ada, langkah yang sama bisa Anda jalankan sendiri:
```
git clone -b stable https://github.com/RafinityDigital/macpanel ~/MacPanel/server/panel
cd ~/MacPanel/server/panel
./install.sh --dry-run
./install.sh
```
`./install.sh --build` merakit panel di Mac ini, bukan mengunduhnya, dan memasang Go, Node, serta pnpm lewat Homebrew bila belum ada. Kode yang tidak tepat sebuah rilis selalu dirakit.

- **"could not be downloaded"**: belum ada yang diubah. Periksa koneksi internet, lalu coba lagi beberapa menit kemudian.
- **"was refused"**: paket yang diunduh tidak lolos pemeriksaan. Paket itu tidak dipakai dan belum ada yang diubah. Mohon laporkan.

## Memperbarui MacPanel
Halaman **Pembaruan** memberi tahu bila ada versi baru dan memasangnya lewat tombol **Perbarui MacPanel**. Dari versi 0.3.1 ke bawah, atau bila panel tidak bisa dibuka, pasang dari Terminal:
```
cd ~/MacPanel/server/panel
git pull --ff-only
./install.sh --yes
```
Situs, database, akun, dan berkas konfigurasi yang Anda ubah tidak disentuh. Panel dimulai ulang di akhir. Isi tiap versi ada di `CHANGELOG.md`.

## Mac yang sama setelah uninstall
**Tingkat 1** (panel saja): jalankan `./install.sh` dari `~/MacPanel/server/panel`. Situs, database, dan akun masih ada. Kunci 2FA di Keychain ikut terhapus saat uninstall, jadi kode lama tidak berlaku: jalankan `~/MacPanel/server/panel/panel user 2fa on <nama>` untuk kunci baru. Koneksi proxy, DNS terenkripsi, dan pengelola firewall dinyalakan lagi dari panel. Bila lokasi backup di disk eksternal, pilih lagi lokasinya supaya backup juga berjalan saat disk dicolok.

**Tingkat 2** (aplikasi dihentikan): sama seperti di atas, lalu nyalakan yang Anda perlukan. Datanya masih ada dan dipakai lagi, tidak dibuat ulang.
```
macpanel setup db mariadb            # begitu juga mysql, pgsql
macpanel service start php-8.4       # begitu juga redis, mailpit
macpanel app install docker          # hanya memasang lagi LaunchAgent-nya
macpanel setup workers               # worker dan cron yang disimpan saat uninstall
```
Blokir port dilepas di tingkat ini: pasang lagi di **Sistem > Firewall & port**. Uptime Kuma tanpa Docker dan Adminer tidak punya pemasang di panel; LaunchAgent Uptime Kuma ada di `config.tar.gz` pada backup.

**Tingkat 3** (semua dihapus): perlakukan seperti Mac baru dengan backup. Backup akhir ada di folder `macpanel-final-...` yang Anda pilih saat uninstall.

## Tab Proxy
Kodenya ikut terpasang bersama panel, tetapi proxy **tidak** menyala sendiri: memasang aplikasi jaringan dan layanan administrator butuh kata sandi dan persetujuan Anda. Lakukan sekali di **Sistem > Proxy**:
1. **Cloudflare WARP:** **Tambah koneksi**, pilih Cloudflare WARP, isi kata sandi Mac. Setujui ekstensi jaringan bila macOS memintanya, lalu tekan **Sambungkan WARP**. Mac baru mendapat pendaftaran WARP baru.
2. **Akun VPN** (Trojan, VLESS, dan lainnya): **Tambah koneksi**, lalu tempel tautan atau URL langganannya. Sesudah uninstall tingkat 1 dan 2 daftarnya masih ada; cukup tekan **Jalankan**.
3. **Semua aplikasi:** pilih koneksinya, pilih **Semua aplikasi**, isi kata sandi Mac, tekan **Siapkan**, lalu nyalakan sakelar **Proxy**.
4. **Mode ketat** dan **DNS terenkripsi** mulai dalam keadaan mati di Mac baru. Nyalakan bila perlu.

Pengecualian server Tailscale, uji UDP, dan pengembalian WARP ke mode Proxy diurus panel; tidak ada yang perlu diatur. Pada versi macOS yang belum dikenal rilis MacPanel ini, **Siapkan** ditolak dengan alasannya: perbarui MacPanel dulu.

## Mac baru dengan backup lama
Situs, database, worker, dan cron dikembalikan dari panel. Yang Anda siapkan: panel, mesin database, dan versi PHP yang dipakai situs lama.
1. Ingin akun dan riwayat panel yang lama? Sebelum memasang, buat folder `~/.config/macminiops/panel` dan salin `panel.db` dari backup ke sana. Bila tidak, lewati; akun baru dibuat di akhir pemasangan.
2. Pasang seperti Mac baru, dengan tumpukan umum: `./install.sh --yes --with recommended`. Bila `panel.db` lama dipakai, buat kunci 2FA baru: `~/MacPanel/server/panel/panel user 2fa on <nama>`.
3. Colokkan disk backup dan pasang `age` untuk membuka `.env`: `brew install age`. Siapkan kunci privat `age` yang Anda simpan di luar Mac lama.
4. Buka **Backup**, lalu **Pulihkan dari backup**. Pilih backupnya, tempel kunci, tekan **Periksa backup**. Panel memeriksa keutuhan setiap berkas dulu; backup yang rusak atau tidak lengkap ditolak dengan alasannya.
5. Centang situs, database, worker, dan cron yang diinginkan. Yang belum bisa dipilih menyebut sebabnya, misalnya PHP 8.2 belum terpasang, dengan tautan ke halaman pemasangannya. Bila backup tidak mencatat sebuah database milik situs mana, panel bertanya.
6. Tekan **Lihat rencana**, baca, lalu **Pulihkan**. Hasilnya tampil per situs: berhasil, perlu tindakan, atau gagal di langkah mana dan apa yang harus dilakukan. Satu situs yang gagal tidak menghentikan yang lain. Menjalankannya lagi melewati yang sudah selesai.
7. Buka tiap situs dan periksa. Setelah itu nyalakan worker dan cron satu per satu di **Worker dan cron**, tombol **Nyalakan**. Semuanya dipulihkan dalam keadaan mati supaya antrean dan email tidak langsung berjalan.
8. Tailscale: `macpanel tailscale install --apply`, `tailscale up`, lalu buka **Sistem > DNS**. IP-nya baru, jadi DNS untuk perangkat lain perlu disesuaikan.
9. Percayai sertifikat baru di setiap perangkat; CA lama sengaja tidak ada di backup.
10. Terakhir, pilih lokasi backup. Backup Mac lama di folder yang sama ikut dihitung dalam retensi, jadi pindahkan dulu bila ingin disimpan.

### Yang dilakukan panel saat memulihkan
- **Tidak menimpa.** Folder, alamat, database, worker, dan cron yang sudah ada di Mac ini dilewati, juga saat dijalankan ulang. Situs dan database yang sudah ada hanya diganti bila Anda mencentangnya sendiri, dan versi sekarang disimpan dulu; lihat "Mengembalikan satu situs atau database" di bab Backup.
- **Backup sebagian** tetap bisa dipakai. Database yang tidak ada di dalamnya disebut namanya, beserta backup terakhir yang memuatnya.
- **Kunci** hanya dipakai selama pemulihan. Tidak disimpan, tidak dicatat di log atau riwayat pekerjaan. Tanpa kunci, situs tetap dipulihkan tetapi tanpa `.env`, dan ditandai.
- **Database** dibuat bersama penggunanya sendiri, dengan kata sandi lama bila tersimpan. Bila tidak, kata sandi baru dibuat dan `.env` disesuaikan; hasilnya menyebutkan itu. Jadwal di dalam database (EVENT) ikut dimatikan.
- **Paket dan build** (Composer, npm, pnpm, uv, pip) menjalankan kode proyek sebagai pengguna Anda. Langkah ini bisa dimatikan. Migrasi database tidak pernah dijalankan.
- **Folder rumah atau akhiran domain yang berbeda** disesuaikan di `.env`, nginx, worker, dan cron. Nama variabel yang berubah disebut di hasil.
- **Alamat** memakai pengaturan nginx lama bila masih sah. Bila tidak, alamat didaftarkan dengan pengaturan standar dan itu disebut. Situs berkata sandi tidak pernah didaftarkan tanpa kata sandinya.

### Dari Terminal
```
macpanel restore list                             # backup di semua disk yang terpasang
macpanel restore check <folder> --key-stdin < kunci-age.txt
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin < kunci-age.txt         # rencana saja
macpanel restore apply <folder> --sites all --dbs all --tasks all --key-stdin --yes < kunci-age.txt
```

### Yang masih manual
- Paket Homebrew lain: `macpanel restore plan <folder>` membandingkan, `macpanel restore packages <folder> --yes` memasang versi terbarunya. Aplikasi Mac hanya ikut dengan `--casks`.
- php.ini, my.cnf, dan LaunchAgent lain ada di `config.tar.gz`. Bongkar ke folder terpisah, bandingkan, lalu salin yang Anda perlukan: `mkdir ~/lama && tar -xzf config.tar.gz -C ~/lama`.
- Folder tambahan ada di `folders.tar.gz`. Ambil lewat **Jelajahi** di halaman Backup, atau `tar -xzf folders.tar.gz -C ~/lama`.
- Koneksi proxy ada di arsip rahasia. Volume Docker tidak ada di backup.
- Backup yang dibuat MacPanel versi lama tidak memuat worker, cron, dan daftar paket. Halaman pemulihan menyebut apa yang kurang; sisanya tetap bisa dipulihkan.

## Uji backup sebelum dibutuhkan
**Uji pulih** (bab Backup) memulihkan backup ke tempat sementara secara berkala. Jalankan juga **Periksa backup** sesekali selagi Mac lama masih hidup, supaya kekurangan backup ketahuan sebelum dibutuhkan. Pemulihan ke Mac lain dan pemulihan situs yang dilayani Apache belum pernah diuji pada mesin sungguhan. Simpan Mac lama dan backupnya sampai semua situs dan database selesai Anda periksa.
