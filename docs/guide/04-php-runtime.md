# Runtime

## PHP
Beberapa versi PHP (8.2 dan yang lebih baru) dapat dipasang berdampingan. Setiap situs memilih versinya sendiri, dan tiap versi memiliki pool PHP-FPM sendiri. Seri baru muncul di **Pembaruan**, tab Versi baru, begitu tersedia di Homebrew.

### Versi PHP untuk web dan terminal
- **Web**: ditentukan per situs (soket FPM di konfigurasinya). Ringkasannya tampil di kartu **Versi PHP default**.
- **Terminal (CLI)**: perintah `php` memilih versi lewat shim, dengan urutan: berkas `.php-version` di folder itu atau di atasnya, lalu situs MacPanel yang foldernya mencakup folder itu (jadi sama dengan web), lalu **default global** yang diatur di kartu tadi.
- Beberapa versi tetap terpasang berdampingan; hanya perintah `php` yang memilih satu. Perintah dengan nomor, misalnya `php8.4`, selalu memakai versi itu.
- Aktifkan sekali di Terminal: `macpanel php shims` (menambah satu blok PATH ke `~/.zshrc` dengan cadangan; batalkan dengan `macpanel php shims --remove`). Lalu buka terminal baru. Cek dengan `macpanel php which`.
- Hanya terminal interaktif zsh yang memakai shim. Worker dan cron memakai versi yang Anda pilih di formulirnya; pilih versi yang sama dengan situsnya. Tanpa pilihan, yang dipakai `php` bawaan Homebrew, sama seperti skrip non-interaktif.

### Mengatur satu versi PHP
Di menu **Runtime**, pasang atau hapus versi PHP. Versi yang masih dipakai situs (juga situs yang dijeda atau dilayani Apache), worker, atau cron tidak bisa dihapus. Tekan **Kelola** pada sebuah versi untuk mengaturnya:
- **Ekstensi**: sakelar untuk ekstensi PECL (redis, apcu, xdebug, imagick, dan lain-lain). Ekstensi bawaan PHP Homebrew sudah terkompilasi dan tidak dapat dimatikan.
- **Pengaturan**: nilai umum seperti `memory_limit`, `upload_max_filesize`, `max_execution_time`, serta pool FPM (mode proses dan `pm.max_children`, dengan pemeriksaan konsistensi). Berlaku untuk website, bukan untuk terminal. Bila PHP-FPM versi itu sedang Anda hentikan, pengaturan dan ekstensinya tetap disimpan dan baru berlaku saat dinyalakan.
- **FPM dan log**: mulai ulang FPM versi itu dan baca lognya.

Batas untuk terminal (mis. `memory_limit` bagi test suite besar) diatur dengan berkas `.ini` di `/opt/homebrew/etc/php/<versi>/conf.d/`, misalnya `zz-lab-memory.ini`. Nilai pool FPM tetap mengalahkannya untuk website.

**Composer** dipasang dan diperbarui dari halaman yang sama. Perintah composer per proyek ada di tab Deploy situsnya.

## Runtime
Node, pnpm, Go, dan Python dikelola oleh `mise`. Menu ini memperlihatkan versi yang terpasang dan memungkinkan memasang versi lain atau mengubah versi default. Versi yang dipakai sebuah proyek tidak bisa dihapus. Pemasangan berjalan di latar belakang; progresnya tampil di pojok kanan bawah.

Bila `mise` belum ada, halaman ini menampilkan satu kartu dengan tombol **Pasang mise** (dari Terminal: `macpanel setup mise`). Sesudah terpasang, kartu tiap runtime muncul di tempatnya.

## Worker dan cron
Menu **Worker dan cron** adalah pengganti Supervisor dan crontab, berjalan di atas launchd.
- **Worker**: proses yang selalu hidup dan dihidupkan ulang otomatis (queue Laravel, bot, dan sejenisnya). Tentukan folder kerja, perintah, versi PHP, dan jumlah proses.
- **Cron**: tugas terjadwal: tiap N menit atau jam, harian, mingguan, bulanan, saat Mac menyala (setelah login), atau ekspresi cron 5 kolom.
- **Tipe**: PHP, Node, dan Python (satu perintah), Shell (skrip zsh beberapa baris), atau Kunjungi URL. Skrip Shell berjalan bebas sebagai akun Anda, jadi tempel hanya skrip yang Anda pahami.
- **Ubah** (ikon pensil) membuka isi tugas yang sekarang: perintah atau skrip, folder, versi PHP, jumlah proses, dan jadwalnya. Hanya yang Anda ubah yang diganti; variabel lingkungannya tetap. Worker dimulai ulang sesudah disimpan. Bila versi barunya tidak bisa dimuat, yang lama dipasang lagi. Namanya tidak bisa diubah. Isi tugas hanya bisa dibuka admin, karena skripnya bisa memuat kata sandi.
- **Jeda** menghentikan tugas, dan tetap mati juga sesudah Mac dimulai ulang, sampai Anda menekan **Nyalakan**. Yang dikembalikan dari backup juga tersimpan mati.
- Cron yang gagal, dan worker yang terus berhenti, muncul di lonceng **Peringatan** dan dikirim ke ponsel bila notifikasinya diatur (lihat bab Pemantauan).
- Log tiap worker dan cron dapat dilihat dari halaman yang sama (tombol **Log**). Penampilnya sama di seluruh panel: saring menurut kata, 100 atau 500 baris terakhir, **Ikuti** untuk memuat ulang tiap 3 detik, salin, dan unduh.
- **Hasil terakhir** menyebut **Berhasil** atau **Gagal** dengan kode keluarnya. Saringan **Jalan terakhir gagal** menampilkan cron yang perlu diperiksa, dan **Jalankan sekarang** menjalankan sebuah cron di luar jadwalnya.
- Kolom **Tipe dan perintah** memperlihatkan jenis tugas (ikon) dan perintah ringkasnya, misalnya `php artisan schedule:run`; arahkan kursor untuk melihat jalur lengkapnya.

### Saran untuk proyek Laravel

Kartu **Proyek Laravel** di bawah daftar memeriksa situs Laravel Anda dan memberi saran. Tidak ada yang dibuat otomatis.
- Proyek dikenali dari situs nginx yang foldernya berisi `artisan`. Yang dibaca: ada tidaknya tugas terjadwal di kode, nilai `QUEUE_CONNECTION` (hanya nilai itu yang dibaca dari `.env`), dan apakah ada kode yang mengirim job ke antrean.
- **Scheduler (cron)** dibutuhkan hanya bila kode punya tugas terjadwal. Status **Disarankan** berarti ada tugas tetapi belum ada cron `schedule:run` setiap menit; tombol utama membuatnya.
- **Worker queue** dibutuhkan hanya bila `QUEUE_CONNECTION` bukan `sync` dan ada kode yang mengirim job. Dengan `sync` atau tanpa job, statusnya **Tidak perlu**.
- Untuk yang **Tidak perlu**, tersedia tombol pelan **Buat manual** bila Anda tetap ingin membuatnya. **Sudah ada** berarti tugas sejenis sudah terdaftar.
- Setiap tombol membuka dialog konfirmasi berisi nama, folder, perintah, dan jadwal; pembuatan butuh verifikasi ulang. Tugas berjalan lewat launchd setelah Anda login di Mac.
