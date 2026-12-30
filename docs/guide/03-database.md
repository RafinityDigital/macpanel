# Database

Semua server database mendengarkan hanya di `127.0.0.1`; tidak ada yang terbuka ke jaringan.

| Mesin | Port | Catatan |
|---|---|---|
| MariaDB | 3306 | Port bawaan MySQL/MariaDB; mesin bawaan saat membuat database baru |
| MySQL | 3307 | Berjalan berdampingan dengan MariaDB |
| PostgreSQL | 5432 | |
| Redis | 6379 | Hanya loopback; kata sandi opsional (lihat bagian Redis) |

## Memasang mesin database atau Redis
Mesin yang belum ada punya tombol **Pasang** di halaman ini, juga di **Aplikasi**. Satu mesin sudah cukup untuk mulai.

Dialognya menyebut besar unduhan (dibaca dari Homebrew), ruang disk, port, dan apakah data lama dipakai lagi. Bila portnya sedang dipakai program lain, nama programnya tertulis di sana dan tidak ada yang diunduh. Tutup program itu, lalu tekan **Periksa lagi**.

Pemasangan berjalan di latar belakang dan mesinnya tampil begitu selesai. Kata sandi root dibuat acak. Data yang sudah ada tidak ditimpa. Bila berhenti di tengah, pesannya menyebut langkah terakhir; tekan **Pasang** lagi untuk melanjutkan.

Dari Terminal: `macpanel setup db mariadb` (juga `mysql`, `pgsql`) dan `macpanel setup redis`.

## Menyambung dari aplikasi

Klien yang terhubung lewat `localhost` memakai socket `/tmp/mysql.sock` yang menunjuk ke MariaDB. Untuk MySQL gunakan `127.0.0.1` dengan port 3307.

## Ganti versi mesin database

Kartu **Versi mesin database** di halaman Database menampilkan PostgreSQL, MariaDB, dan MySQL. Tombol **Ganti versi** membuka daftar versi: yang **Aktif**, **Terpasang**, **Tersedia**, dan yang lebih lama (tidak bisa dipilih, menurunkan versi tidak didukung).

Dua pilihan:

- **Pasang dan latih**: memasang versi tujuan bila belum ada, lalu melatih pada salinan data Anda. Data asli hanya dibaca, dan versi aktif tidak berubah. Aman untuk dicoba kapan saja.
- **Pasang, latih, dan ganti**: setelah latihan lolos, panel menghentikan penulisan (aplikasi hanya bisa membaca selama data disalin dan diverifikasi), menukar layanan, lalu memverifikasi ulang.

Perlu diketahui:

- Ada **jeda penulisan** selama penyalinan. Jangan matikan Mac atau tutup MacPanel sampai selesai.
- Gagal di mana pun (selisih data, layanan tidak naik) berarti versi lama dinyalakan lagi otomatis dan penulisan dibuka kembali.
- Data versi lama **tidak dihapus**. Dump yang dipakai pindah (berisi hash kata sandi) disimpan di `backup/db-switch-*`; hapus sendiri bila sudah yakin.
- Tombol ini selalu aktif, tetapi tetap meminta verifikasi ulang dan mengetik nama formula tujuan. **Buat backup dulu** (halaman Backup), sebaiknya ke disk eksternal.
- Setelah pindah, MySQL berjalan lewat launchd (`com.macminiops.mysql`), bukan `brew services` lagi.

Bila MacPanel atau Mac berhenti di tengah pindah versi, jalankan `macpanel db recover` di Terminal. Tanpa `--yes` ia hanya mendiagnosis (kunci basi, penulisan masih terkunci, layanan mati, konfigurasi yang menunjuk versi baru, folder sisa). Dengan `--yes` ia memulihkan versi lama tanpa menghapus apa pun. Bila konfigurasi sudah menunjuk versi baru dan layanan **sedang menjawab**, ia sengaja tidak mengubah apa-apa dan meminta keputusan Anda, karena mengembalikan otomatis bisa menghilangkan data yang sudah ditulis di versi baru.

Perintah terminalnya ada di bab Perintah macpanel (`macpanel db versions`, `macpanel db upgrade`, `macpanel db rehearse`, `macpanel db switch`).

## Membuat database
Menu **Database** lalu **Buat database**. Panel membuat database dan satu pengguna dengan nama sama, serta kata sandi acak. Kata sandi disimpan di berkas kredensial proyek dan hanya bisa dilihat lewat tombol **Akses** setelah verifikasi ulang; opsional ditulis ke kunci `DB_*` di `.env` proyek.

Pada Laravel isi `.env` seperti berikut (ganti `DB_PORT` sesuai mesin):
```
DB_CONNECTION=mysql
DB_HOST=127.0.0.1
DB_PORT=3306
```
Driver `mysql` dipakai untuk MariaDB maupun MySQL.

## Aksi per database
- **Ukuran** tiap database tampil di sebelah namanya (data + indeks, dibaca langsung dari mesin; bila gagal dibaca, daftar tetap tampil tanpa ukuran).
- **Dump**: menyimpan `<nama>-<mesin>-<waktu>.sql.gz` di `backup/db`.
- **Pulihkan**: memulihkan dari dump database itu atau dari berkas `.sql` atau `.sql.gz` yang Anda unggah (maksimal 256 MB). Hanya bisa ke database yang **kosong**; data yang ada tidak pernah ditimpa. Untuk database yang sudah berisi: **Hapus** (dump terakhir dibuat dulu), buat lagi dengan nama yang sama, lalu pulihkan. Kata sandinya berganti, jadi perbarui `.env` proyeknya. Perintah klien di dalam dump (shell, berkas, pindah server) tidak pernah dijalankan. Hak untuk user lain di dalam dump dilewati: buat lagi user tambahannya di **Akses**.
- **Akses**: melihat kredensial (membutuhkan verifikasi ulang), mengganti kata sandi user proyek (acak, atau pilihan sendiri), dan mengelola user database tambahan (lihat di bawah).
- **Hapus**: menghapus database dan penggunanya; dump terakhir dibuat dulu. Anda harus mengetik ulang nama.

## User database tambahan
Di dialog **Akses**, bagian *User database*, Anda dapat membuat user lain selain user proyek, misalnya untuk laporan hanya-baca atau aplikasi kedua.
- **Hak** per database: *Hanya-baca* (SELECT), *Baca-tulis* (SELECT, INSERT, UPDATE, DELETE), atau *Penuh* (termasuk mengubah struktur). Tidak ada hak global.
- **Host** hanya `127.0.0.1` dan `localhost`; tidak ada user yang dapat terhubung dari mesin lain.
- Kata sandi **acak** (tampil sekali) atau **pilihan sendiri** (12-100 karakter dari huruf, angka, dan `. _ + = : , @ % ^ -`).
- Ganti kata sandi, ubah hak, dan hapus butuh verifikasi ulang; hapus juga meminta mengetik nama user. Hanya user yang dibuat dari panel yang dapat diubah atau dihapus di sini; akun lain tidak disentuh.
- Menghapus database ikut menghapus user tambahannya.
- Tidak tersedia lewat token API (hanya membaca daftar).

## Kata sandi root server database
Kartu *Kata sandi root server database* mengganti akun administrator MariaDB, MySQL (`root`), dan PostgreSQL (`dev`).
- Pilih acak atau sendiri, lalu ketik nama mesin untuk konfirmasi (butuh verifikasi ulang).
- Panel memeriksa kata sandi lama masih cocok, mengganti, menyimpan ke berkas rahasia pemilik mesin, lalu memverifikasi login dengan kata sandi baru. Bila verifikasi gagal, berkas dikembalikan.
- Perbarui koneksi di klien yang memakai akun root (mis. DBeaver). Proyek memakai user sendiri sehingga tidak terpengaruh.
- Tidak tersedia lewat token API.

## Query lambat
Kartu **Query lambat** di halaman Database menampilkan query yang paling banyak memakan waktu, dan databasenya. Hanya admin yang bisa melihatnya. Tombol di atas halaman langsung menuju ke sana.

Query yang sama digabung menjadi satu baris: waktu total, berapa kali dijalankan, rata-rata, terlama, baris yang dibaca, dan kapan terakhir terlihat. Yang masuk daftar hanya query yang pernah berjalan lebih dari setengah detik. Angka dan teks di dalam query diganti `?`, karena bisa berisi data pelanggan. Bila panel tidak yakin semua nilainya tersamarkan, seluruh teksnya disembunyikan.

Panel tidak mengubah pengaturan database sebelum Anda menekan tombolnya:

| Mesin | Menyalakan pencatatan | Yang perlu diketahui |
|---|---|---|
| MariaDB | Tanpa mulai ulang | Catatannya sebuah berkas di Mac ini yang berisi nilai asli query. Hanya akun yang menjalankan panel yang bisa membacanya. Setelah lebih dari 5 MB catatannya diarsipkan dan daftarnya mulai lagi dari awal; lima arsip terakhir disimpan |
| MySQL | Sudah menyala dari awal | MySQL menyimpan bentuk query tanpa nilainya, dan tidak membutuhkan berkas log. Pencatatan ini bawaan MySQL dan selalu menyala, jadi tidak ada tombol untuk mematikannya. Daftarnya kosong lagi setiap MySQL dimulai ulang |
| PostgreSQL | Perlu mulai ulang sekali | Dialognya menyebut situs yang ikut terputus. Bila PostgreSQL tidak naik lagi, pengaturan lama dikembalikan. PostgreSQL tidak mencatat baris yang dibaca dan kapan query terakhir berjalan, jadi panel menampilkan jumlah data |

Untuk MariaDB batas setengah detik itu adalah `long_query_time` di **Pengaturan server**, dan bisa Anda ubah di sana, paling kecil 0,1 detik.

Tanda **Mungkin butuh indeks** muncul bila sebuah query membaca jauh lebih banyak daripada yang dikirimnya. Biasanya indeks di kolom setelah `WHERE` atau `JOIN` membantu. Panel tidak pernah menjalankan query itu lagi dan tidak pernah membuat indeks; coba dulu di salinan database.

**Kosongkan daftar** menghapus catatannya setelah Anda mengetik nama mesinnya, misalnya untuk mengukur lagi sesudah perbaikan. Database dan isinya tidak berubah.

Bila daftarnya tidak bisa dibaca, kartu ini menyebut sebabnya:

- **Kata sandi ditolak**: kata sandi administrator mungkin diganti di luar panel. Isi kata sandi yang berlaku sekarang di kartu itu (`root` untuk MariaDB dan MySQL, `dev` untuk PostgreSQL), lalu tekan **Coba dan simpan**. Panel mencobanya dulu ke server dan hanya menyimpannya bila diterima. Kata sandi di server tidak diubah. Setelah lima kali salah, isian untuk mesin itu ditutup selama 15 menit.
- **Panel tidak menyimpan kata sandinya**: mesin itu tidak dipasang lewat panel, atau catatannya hilang. Bila Anda punya backup rahasia, pulihkan berkas `db.env` dari sana.
- **Akun panel belum boleh membaca query**: kata sandinya benar, tetapi izin akunnya kurang. Untuk PostgreSQL, tekan **Beri izin**: akun panel menjadi administrator PostgreSQL, sama seperti di pemasangan MacPanel yang baru. PostgreSQL tidak dimulai ulang. Untuk MariaDB dan MySQL, kembalikan hak penuh akun root.

Dari Terminal: `macpanel db slow mariadb` (juga `mysql`, `pgsql`), lalu `on`, `off`, atau `clear` di belakangnya. Untuk kata sandi yang ditolak: `macpanel db login mariadb`.

## Pengaturan server
Bagian **Pengaturan server** mengubah nilai penting MariaDB, MySQL (`max_connections`, `innodb_buffer_pool_size`, `max_allowed_packet`, `long_query_time`) dan Redis (`maxmemory`, kebijakan eviction, AOF, save). Nilai disimpan di berkas khusus panel, server dimulai ulang sebentar, dan bila gagal naik, perubahan dikembalikan otomatis. Bila server itu sedang Anda hentikan, nilainya disimpan dan baru berlaku saat dinyalakan.

**Tulis query lambat ke berkas** adalah saklar `slow_query_log` MySQL, untuk alat lain yang membaca log itu. Kartu Query lambat tidak membutuhkannya.

- Berkasnya memuat data asli orang yang memakai situs Anda, misalnya nama dan email. Nyalakan hanya selama dibutuhkan. Hanya akun macOS Anda yang bisa membacanya, dan panel tidak pernah menampilkan isinya.
- Bila Anda belum memilih batas waktu, kolomnya diisi 0,5 detik saat saklar dinyalakan. Batas yang terlalu kecil membuat berkasnya cepat besar.
- Setelah lebih dari 5 MB berkasnya diarsipkan sekali sehari; lima arsip terakhir disimpan.
- Mematikan saklar tidak menghapus berkasnya. **Hapus berkas log**, di bawah saklar itu, menghapus isinya beserta arsipnya setelah Anda mengetik `mysql`. Ukurannya ada di samping tombol, yang hanya tampil selama berkasnya berisi. Bila saklarnya masih menyala, MySQL menulis lagi dari awal berkas.
- Dari Terminal: `macpanel db slow mysql clear-log --yes`. Yang dihapus hanya log yang ditulis lewat saklar ini. Log di tempat lain yang Anda pilih sendiri di `my.cnf` tidak disentuh.

Untuk MariaDB, bagian ini hanya menunjukkan apakah pencatatannya menyala. Tombolnya ada di kartu Query lambat.

## Adminer
Bila Adminer terpasang, `https://db.lab` menyediakan antarmuka web untuk MariaDB, MySQL, dan PostgreSQL. Installer MacPanel tidak memasangnya; penggantinya, pgAdmin dan phpMyAdmin, ada di katalog aplikasi Docker. Pilih sistem yang sesuai dan isi server serta port:
| Sistem | Server |
|---|---|
| MySQL / MariaDB | `127.0.0.1:3306` (MariaDB) atau `127.0.0.1:3307` (MySQL) |
| PostgreSQL | `127.0.0.1:5432` |

Gunakan kredensial proyek dari menu Database. Kata sandi akun administrator server ada di berkas rahasia milik pemilik mesin dan tidak dibagikan lewat panel.

## Redis
Penelusur Redis di halaman Database memungkinkan mencari dan melihat kunci, serta menghapusnya (hanya admin).

Redis hanya mendengar di loopback, tetapi proses lain di mesin yang sama tetap bisa memakainya bila tanpa kata sandi. Untuk mewajibkan kata sandi, jalankan di Terminal:

```
macpanel redis password status     # keadaan sekarang (tidak menampilkan kata sandi)
macpanel redis password enable     # buat kata sandi acak, pasang di redis.conf, mulai ulang Redis
macpanel redis password disable    # kembalikan seperti semula
```

- Kata sandi disimpan di `~/.config/macminiops/redis.env` (izin 0600). Lihat dan salin sendiri dari berkas itu untuk aplikasi atau klien seperti DBeaver; jangan dikirim ke chat.
- `macpanel redis` dan penelusur di panel memakainya otomatis; kata sandi tidak pernah muncul di argumen proses.
- Aplikasi Anda yang memakai Redis harus diberi kata sandi itu (di Laravel: `REDIS_PASSWORD` pada `.env`). Aplikasi yang tidak memakai Redis (cache `array`, antrean `sync`, sesi `file`) tidak terpengaruh.
- `enable` membuat cadangan `redis.conf` bertimestamp dan memverifikasi bahwa koneksi tanpa kata sandi ditolak; bila gagal, konfigurasi dikembalikan otomatis. Redis harus sedang berjalan, juga untuk `disable`. Bila `redis.conf` sudah memuat `requirepass` yang Anda atur sendiri, perintah berhenti tanpa mengubah apa pun.

## Klien lain
Aplikasi seperti DBeaver dapat terhubung langsung ke `127.0.0.1` pada port di atas. Dari komputer lain gunakan SSH tunnel ke Mac ini.
