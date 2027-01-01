# Pemecahan masalah

## `https://panel.lab` tidak terbuka
1. Pastikan perangkat Anda tersambung ke jaringan privat (Tailscale aktif).
2. Pastikan DNS untuk domain `.lab` mengarah ke Mac ini (Split DNS). Cek dengan `dig panel.lab`.
3. Peringatan sertifikat: pasang dan percayai CA lokal (mkcert) di perangkat Anda. Langkah untuk iPhone dan iPad ada di bab Website.
4. Respons **403** berarti Anda mengakses dari luar jaringan privat, atau perangkat Anda tidak ada di daftar **Perangkat yang boleh membuka panel** (halaman Keamanan).
5. Halaman **MacPanel sedang dimulai ulang** yang tidak hilang setelah beberapa menit (kode **502**) berarti nginx hidup tetapi panel tidak menjawab. Di Terminal Mac, jalankan `macpanel setup check`; ia menyebut bagian yang bermasalah. Bila panel masih bisa dibuka, daftar yang sama ada di **Pengaturan**, kartu **Kesehatan pemasangan**, lengkap dengan sebab dan langkah berikutnya.

## Panel tidak berjalan
Cara termudah: jalankan lagi `./install.sh --yes` dari `~/MacPanel/server/panel`. Pemasang mengunduh lagi panelnya (atau merakitnya, bila kode Anda tidak tepat sebuah rilis), menjalankannya, lalu memeriksa tiap bagian. Data dan pengaturan Anda tidak disentuh.

Untuk memulai ulang panel saja, pilih **Jalankan ulang MacPanel** di ikon menu bar, atau di Terminal:
```
macpanel restart
macpanel logs        # sebabnya, bila panel tetap tidak menjawab
```
Bila perintah itu tidak ada (versi 1.9.1 ke bawah), pakai dua perintah ini:
```
launchctl bootout gui/$(id -u)/com.macminiops.panel
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.macminiops.panel.plist
```
Bila perintah kedua menjawab `Input/output error`, panel yang lama belum selesai berhenti; tunggu beberapa detik lalu ulangi. Jangan memakai `launchctl kickstart -k`, karena ia mematikan prosesnya secara paksa. Log panel ada di `~/Library/Logs/panel.log`.

## Situs menampilkan 403, 500, 502, atau 503
Halaman galat dari nginx menyebut kodenya di bagian bawah. Dari perangkat di Tailscale Anda, sebabnya ikut tertulis di sana beserta tautan ke panel.

**502** berarti nginx tidak mendapat jawaban dari yang ada di belakangnya:
- **Situs PHP**: PHP-FPM versi itu tidak berjalan atau versinya tidak terpasang. Periksa menu **Aplikasi** dan **Runtime**.
- **Situs Proxy**: tidak ada aplikasi yang menjawab di port itu. Proyek Go, Python, dan Next.js dari Pasang cepat dijalankan lewat **Worker dan cron**; container lewat halaman **Docker**.
- **Situs Apache**: Apache tidak berjalan. Periksa menu **Aplikasi**.

**500** berarti aplikasinya sendiri gagal. Sebabnya ada di tab **Log** situs: pilih **Aplikasi** (Laravel: `storage/logs/laravel.log`) atau **PHP**. Untuk Go, Python, dan Next.js, buka log workernya di **Worker dan cron**.

**403** biasanya berarti foldernya belum berisi `index.php` atau `index.html`, Anda membukanya dari luar jaringan privat, batas IP di tab **Akses** menolak Anda, atau WAF memblokir permintaannya. Untuk tahu yang mana, cari nomor permintaan di halaman itu lewat **WAF > Ringkasan**. Bila sebabnya **Diblokir otomatis**, buka alamatnya di **WAF > Daftar blokir > Kelola**.

**503** berarti situsnya sedang dijeda, atau mode perawatannya menyala. Lihat menu **Website**. Bila hanya alamat publiknya yang begitu, mode darurat sedang menyala: tekan **Buka lagi** di **WAF > Ringkasan**. Bila yang mendapat 503 hanya API, webhook, atau mesin pencari, **Sedang diserang** sedang menyala: masukkan alamatnya ke **Alamat yang dikecualikan** di tab **Publik** situsnya, atau matikan modenya.

## Alamat publik yang baru belum bisa dibuka
Lihat tab **Publik** situsnya. **Menunggu Cloudflare** berarti alamatnya belum diumumkan ke internet; tunggu sampai 15 menit tanpa mematikannya. Bila panel sudah menyebutnya terbuka tetapi browser Anda masih berkata tidak ditemukan, browser itu membukanya terlalu dini. Coba dari perangkat lain, atau tunggu beberapa menit.

## Situs rusak atau datanya terhapus
Kembalikan dari backup: **Backup**, **Pulihkan dari backup**, lalu centang hanya situs dan database itu. Versi yang sekarang disimpan dulu, jadi langkah ini bisa dibatalkan. Lihat "Mengembalikan satu situs atau database" di bab Backup.

## Sebuah aksi gagal atau tampak macet
Buka **Pekerjaan** di bilah atas, lalu klik barisnya: sebabnya dan log lengkapnya ada di sana. **Antre** berarti pekerjaan lain sedang berjalan; tunggu saja. Pemasangan aman diulang.

## Tidak bisa login ke Adminer
Pilih sistem yang tepat (MySQL untuk MariaDB dan MySQL, PostgreSQL untuk Postgres), isi server `127.0.0.1:<port>`, dan pakai kredensial proyek dari menu Database. Port MariaDB 3306, MySQL 3307, PostgreSQL 5432.

## Aplikasi Laravel tidak terhubung ke database
Cocokkan `DB_PORT` di `.env` dengan mesinnya: 3306 untuk MariaDB, 3307 untuk MySQL. Setelah mengubah `.env`, jalankan `php artisan config:clear`.

## Lupa kata sandi atau kehilangan perangkat 2FA
Gunakan satu recovery code saat login. Bila tidak ada, di Terminal Mac jalankan `~/MacPanel/server/panel/panel user 2fa off <nama>`, masuk dengan kata sandi, lalu nyalakan 2FA lagi di **Profil saya**. Kata sandi dapat diganti dengan `~/MacPanel/server/panel/panel user passwd <nama>`; ini juga membuka akun yang terkunci karena terlalu banyak percobaan salah. Tanpa itu, kuncinya hilang sendiri setelah 15 menit.

## Akun baru tidak bisa membuka menu
Akun dengan kata sandi sementara hanya dapat mengganti kata sandi dulu. Setelah diganti, semua menu terbuka. Bila kata sandi sementara hilang, admin dapat mereset dari menu Pengguna.

## Kata sandi root database diganti tetapi aplikasi gagal terhubung
Hanya klien yang memakai akun root yang terpengaruh. Perbarui koneksi di klien tersebut. Proyek memakai user sendiri dan tidak berubah.

## Panel tidak bisa masuk ke database
Kata sandi administratornya mungkin diganti di luar panel. Buka **Database**, kartu **Query lambat**, pilih mesinnya, isi kata sandi yang berlaku sekarang, lalu tekan **Coba dan simpan**. Dari Terminal: `macpanel db login mariadb` (juga `mysql`, `pgsql`). Kata sandi di server tidak diubah.

## Disk penuh
**Sistem > Ruang disk** menunjukkan folder terbesar, termasuk VM Docker, dan yang aman dibersihkan lewat **Tinjau pembersihan**. Backup lama dibersihkan dari halaman Backup. Di pembersih disk, entri **Image Docker yatim dan cache build lama** hanya membuang image tanpa nama dan cache build lebih dari 7 hari (butuh Docker hidup); image aplikasi, volume, dan data tidak disentuh.

## Aplikasi kehilangan internet saat proxy menyala
Buka **Sistem > Proxy**. Bila tertulis internet ditahan, mode ketat sedang menahan lalu lintas karena koneksinya tidak menjawab: sambungkan ulang, pilih koneksi lain, atau matikan sakelar **Proxy**. Bila panel tidak bisa dibuka dan cakupan **Semua aplikasi** menyala, jalankan di Terminal Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`.

## Mac tidak terjangkau setelah dimulai ulang
Panel, situs, dan database baru berjalan setelah Anda login di layar Mac, bukan sejak Mac menyala. Bila FileVault aktif, disknya juga masih terkunci. Selama itu Tailscale belum berjalan.

**FileVault aktif, macOS 26 ke atas.** Disknya bisa dibuka lewat SSH bila **Login Jarak Jauh** aktif dan Mac tersambung ke jaringan:

1. Pakai perangkat di jaringan rumah yang sama. Bila Anda di luar, masuk dulu ke perangkat rumah lain yang bisa Anda jangkau. Alamat dan nama Tailscale Mac ini belum bisa dipakai.
2. Jalankan `ssh <akun>@<IP rumah Mac>`, lalu isi kata sandi akun Mac. Pada tahap ini hanya kata sandi yang diterima, walau SSH di Mac Anda biasanya hanya menerima kunci.
3. Sambungannya terputus sebentar karena disknya sedang dibuka. Sesudah itu SSH berjalan seperti biasa, juga Tailscale yang dipasang dengan `macpanel tailscale install`.
4. Sambungkan **Berbagi Layar** ke Mac itu, lalu login di layarnya. Baru sekarang panel, situs, dan database berjalan.

Siapkan dan coba sekali saat Anda masih di dekat Mac:

- Nyalakan **Login Jarak Jauh** dan **Berbagi Layar** di **Pengaturan Sistem > Umum > Berbagi**.
- Buat IP rumah Mac tetap di router. Catat IP itu dan nama akunnya.
- Mulai ulang Mac, lalu ikuti langkah di atas dari perangkat lain. Bila tidak berhasil, Anda masih bisa login langsung di layarnya.

Penjelasan Apple ada di `man apple_ssh_and_filevault` dan [Managing FileVault in macOS](https://support.apple.com/en-gb/guide/security/sec8447f5049/web).

**FileVault aktif, macOS sebelum 26.** Disknya hanya bisa dibuka di layar Mac. Jangan memulai ulang Mac saat Anda jauh darinya.

**Tanpa FileVault.** SSH dan Tailscale yang dipasang dengan `macpanel tailscale install` berjalan sejak Mac menyala. Panel tetap menunggu login di layar, yang bisa dilakukan lewat **Berbagi Layar**.

## Agen atau skrip mendapat 401/403 dari API
Periksa token di `panelctl whoami`. 401: token salah, kedaluwarsa, atau dicabut (buat baru di Pengaturan). 403 "butuh token tingkat 'full'": aksi tersebut membutuhkan token `full`. 403 "tidak tersedia lewat token API": rute itu sengaja tertutup untuk token.
