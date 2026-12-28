# Mulai cepat: situs Laravel pertama

Dari panel yang masih kosong sampai situs Laravel terbuka di browser. Semua langkah dikerjakan dari panel, kecuali DNS dan sertifikat (langkah 3) yang memakai Terminal Mac satu kali.

Selama ada yang belum beres, kartu **Mulai di sini** di **Ringkasan**, di bawah status server, menampilkan langkah yang sama, dan tombolnya membawa Anda ke tempatnya. Langkah yang sudah beres tidak tampil lagi, jadi ikuti saja dari yang paling atas.

## 1. Pasang PHP dan Composer
1. Buka **Runtime**.
2. Di kartu **PHP**, tekan **Pasang** pada versi yang paling baru. Pemasangan berjalan di latar belakang; progresnya tampil di pojok kanan bawah dan di **Pekerjaan**.
3. Di kartu **Composer**, tekan **Pasang Composer**.

## 2. Pasang mesin database
1. Buka **Database**. Selama belum ada mesin, halaman ini menampilkan kartu **Pasang mesin database**.
2. Tekan **Pasang** pada MariaDB. Pilih MySQL bila server tujuan Anda memakai MySQL. Laravel dari **Pasang cepat** memakai salah satu dari keduanya.
3. Dialognya menyebut besar unduhan, ruang disk, dan port yang dipakai. Tekan **Pasang MariaDB**, lalu masukkan kata sandi panel bila diminta.

Begitu selesai, mesinnya langsung tampil di halaman itu. Kata sandi root dibuat acak dan disimpan di Mac ini; Anda tidak perlu mencatatnya.

Bila dialog berkata port sedang dipakai, sudah ada database lain yang berjalan, misalnya dari DBngin, XAMPP, atau Docker. Tutup program yang disebut, lalu tekan **Periksa lagi**.

## 3. DNS dan sertifikat (sekali saja)
Langkah ini membuat alamat `.lab` bisa dibuka di Mac ini tanpa peringatan sertifikat.
1. Buka **Pengaturan**, lalu tekan **Periksa** di kartu **Kesehatan pemasangan**.
2. Pada baris **DNS untuk .lab di Mac ini** dan **Sertifikat lokal di Mac ini**, tekan **Salin**, lalu jalankan perintahnya di Terminal Mac. Kata sandi Mac Anda akan diminta.
3. Tekan **Periksa lagi**. Kedua baris pindah ke bagian **Beres**.

Bila kedua baris sudah ada di bagian **Beres**, lewati langkah ini.

## 4. Buat situsnya
1. Buka **Website**, lalu tekan **Pasang cepat**.
2. Pilih **Laravel**, isi **Nama situs** (misalnya `toko-saya`), lalu tekan **Pasang** dan masukkan kata sandi panel bila diminta.
3. Tunggu beberapa menit. Panel membuat folder proyek, database, berkas `.env`, tabel awal, dan situsnya. Bila gagal di tengah, semua yang baru dibuat dibersihkan, jadi nama yang sama bisa dipakai lagi.
4. Bila dialognya dibiarkan terbuka, halaman situsnya tampil sendiri begitu selesai. Bila sudah Anda tutup, tekan **Kelola** pada situsnya di **Website**.
5. Tekan **Buka situs**: halaman awal Laravel tampil di `https://toko-saya.lab`.

Berkas proyeknya ada di `~/MacPanel/wwwroot/toko-saya`. Buka folder itu dengan editor Anda dan mulai bekerja.

Sudah punya proyeknya? Pakai **Tambah situs**. Caranya ada di bab Website.

## 5. Sesudah situsnya jalan
- **Antrean dan tugas terjadwal.** Buka **Worker dan cron**. Kartu **Proyek Laravel** memeriksa kode Anda dan menawarkan **Buat scheduler** atau **Buat worker** bila memang dibutuhkan.
- **Database.** Di halaman **Database**, tombol **Akses** menampilkan nama pengguna dan kata sandi database proyek.
- **Backup.** Backup harian sudah terjadwal, tetapi masih di disk yang sama dengan datanya. Pilih disk lain di halaman **Backup**.
- **Ponsel dan laptop lain.** Sambungkan Tailscale di **Sistem**, tab **Tailscale**, lalu percayai sertifikatnya di perangkat itu seperti di bab Website.

## Bila ada yang gagal
- **Pemasangan database berhenti di tengah.** Pesannya menyebut langkah terakhir dan sebabnya, misalnya koneksi internet. Tekan **Pasang** lagi: yang sudah selesai dilewati, dan data yang sudah ada tidak ditimpa.
- **Pekerjaan paket lain sedang berjalan.** Panel mengerjakan satu pemasangan Homebrew dalam satu waktu. Tunggu sampai selesai di **Pekerjaan**, lalu tekan **Periksa lagi**.
- **Situs tidak terbuka.** Lihat **Kesehatan pemasangan** di **Pengaturan**. Halaman itu menyebut bagian yang gagal, sebabnya, dan perintah untuk memperbaikinya.

Kartu **Mulai di sini** bisa ditutup kapan saja, dan tertutup untuk semua akun dan perangkat. Kartu itu juga tidak muncul lagi begitu semuanya pernah beres. Selama masih ada yang belum beres, Anda bisa menampilkannya lagi dari **Kesehatan pemasangan**.
