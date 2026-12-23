# Pengenalan

MacPanel adalah panel web untuk mengelola Mac sebagai server pengembangan: website (nginx), versi PHP, database, runtime, worker dan cron, deploy, backup, dan pemantauan. Cara kerjanya meniru aaPanel/cPanel, tetapi berjalan native di macOS tanpa Docker.

## Cara mengakses
- Buka `https://panel.lab` dari perangkat yang tersambung ke jaringan privat (Tailscale). Dari jaringan lain alamat ini ditolak (403).
- Masuk dengan nama pengguna dan kata sandi, lalu kode 6 digit dari aplikasi autentikator (atau satu recovery code) bila 2FA akun Anda menyala.
- Centang **Percayai perangkat ini** bila ingin perangkat tersebut cukup memakai nama pengguna dan kata sandi selama 30 hari.
- HP atau laptop baru menampilkan peringatan sertifikat? Lihat "Membuka situs dari iPhone atau iPad" di bab Website.

## Peta menu
| Grup | Menu | Fungsi |
|---|---|---|
| Gambaran | Ringkasan | Status keseluruhan: CPU, memori, disk, jaringan, layanan |
| Gambaran | Pantau | Grafik 1 jam, 24 jam, 7 hari, suhu dan kipas, tekanan memori, kesehatan SSD, proses teratas, bandwidth |
| Kelola | Website | Tambah, jeda, hapus, dan atur situs |
| Kelola | Aplikasi | Layanan dan aplikasi opsional |
| Kelola | Database | MariaDB, MySQL, PostgreSQL, Redis |
| Kelola | Runtime | Versi PHP, ekstensi, Node, Go, Python |
| Kelola | Docker | Aplikasi siap pasang, container, proyek Compose, dan image (opsional, dipasang dari Aplikasi) |
| Kelola | Worker dan cron | Proses latar dan tugas terjadwal |
| Sistem | Sistem | Firewall dan port, proses, ruang disk, memori, paket Homebrew, DNS, Tailscale, proxy |
| Sistem | Backup | Jadwal, lokasi, daftar arsip, pembersihan, dan pulihkan dari backup (juga dari Mac lama) |
| Sistem | Pembaruan | Pembaruan versi baru, runtime, aplikasi, alat, dan pustaka, dengan rencana sebelum konfirmasi; pembaruan otomatis (bawaan mati) |
| Sistem | Aktivitas | Riwayat aksi |
| Sistem | Pengaturan | Nama panel, domain lokal, tampilan, notifikasi ponsel, ambang peringatan, token API, cara melepas MacPanel |
| Sistem | Keamanan | Sesi aktif, riwayat login, perangkat tepercaya, perangkat yang boleh membuka panel |
| Sistem | Pengguna | Akun panel: tambah, peran, nonaktifkan, reset, hapus (admin) |
| Sistem | Dokumentasi | Halaman ini |

## Bilah atas

Di bagian atas setiap halaman ada, dari kiri ke kanan:
- **Cari** (`Ctrl K` atau `Cmd K`): lompat ke halaman, situs, layanan, database, tugas, atau dokumen.
- **Peringatan** (lonceng): badge jumlah peringatan aktif, merah bila ada yang penting. Klik membuka daftar bertab Semua, Penting, dan Perhatian; tiap baris membawa ke halaman terkait. Tanpa peringatan, daftar menampilkan "Semua normal".
- **Muat ulang** (ikon putar, pintasan **Shift+R**): meminta data terbaru untuk semua kartu di halaman yang sedang dibuka tanpa me-refresh browser. Data lama tetap tampil sampai yang baru tiba; tooltip menyebut jam pembaruan terakhir. Hanya membaca ulang: aksi berat seperti hitung ulang pemakaian disk atau scan tetap lewat tombol masing-masing.
- **Pekerjaan**: semua pekerjaan panel di latar belakang (pemasangan, pembaruan, penghapusan, backup). Lencana menunjukkan berapa yang sedang antre atau berjalan. Klik membuka daftar bertab **Semua, Berjalan, Antre, Selesai, Gagal, Timeout** dengan jumlahnya; klik satu baris untuk melihat detail dan keluarannya. Pekerjaan terus berjalan di server walau tab ditutup atau halaman dimuat ulang. Rinciannya ada di bab Akun dan keamanan. Proses macOS (CPU dan memori) ada di **Sistem > Proses**.
- **Tema**: terang, gelap, atau mengikuti sistem. Di layar yang sangat sempit tombol ini pindah ke menu profil.
- **Profil**: bahasa, **Profil saya** (nama, avatar, kata sandi, 2FA), Pengaturan, dan keluar.

## Halaman Dokumentasi

Menu **Dokumentasi** memuat panduan ini. Tiap bab punya ikon sendiri agar mudah dibedakan.
- **Cari** di kolom atas daftar bab: hasil diurutkan (judul dulu), menampilkan cuplikan kalimat yang cocok dan jumlah kecocokan.
- **Di halaman ini**: daftar isi bab yang sedang dibuka; klik untuk melompat ke bagiannya (di layar lebar tampil di kanan dan menandai bagian yang sedang dibaca).
- **Sebelumnya** dan **Berikutnya** di bawah bab membawa Anda ke bab di sebelahnya.
- Blok perintah punya tombol **Salin**.
- Panduan mengikuti bahasa antarmuka (Indonesia atau English).

## Daftar yang panjang

Daftar website, database, worker/cron, dan backup punya kolom **Cari** serta tombol halaman (10 baris per halaman) begitu isinya cukup banyak (8 item atau lebih). Mengetik beberapa kata mempersempit hasil: setiap kata harus cocok, huruf besar-kecil tidak berpengaruh, dan karakter seperti `*` atau `%` dicari apa adanya. Di **Aktivitas**, audit dan aksi dimuat 25 baris sekali jalan; tombol "Muat ... lebih lama" mengambil berikutnya, dan pencarian dijalankan di server sehingga menjangkau seluruh riwayat, bukan hanya baris yang sudah tampil.

Tombol halaman bisa dipakai dengan keyboard: setelah sampai di halaman pertama atau terakhir, fokus berpindah ke tombol lawannya.

Di layar HP, tabel panjang (situs, backup, aktivitas, firewall) tampil sebagai kartu bertumpuk supaya tombol aksinya tidak tersembunyi di sisi kanan. Deretan tab yang lebih lebar dari layar bisa digeser; di komputer muncul panah kiri/kanan di ujungnya.

## Tata letak folder
Semua berada di bawah satu folder akar (bawaan `~/MacPanel`, dapat diganti dengan variabel lingkungan `MACPANEL_HOME`).

| Folder | Isi |
|---|---|
| `wwwroot/<situs>` | Berkas setiap situs |
| `server/` | Konfigurasi nginx, panel, skrip `lab`, aplikasi pendukung |
| `backup/` | Dump database dan arsip backup |
| `docs/` | Dokumentasi yang tampil di menu ini |

## Yang sengaja tidak ada
Terminal web dan pengelola berkas.

Panel tidak berjalan sebagai root. Beberapa fitur meminta kata sandi login Mac untuk satu langkah `sudo`: domain lokal, pengelola blokir port, Cloudflare WARP, DNS terenkripsi, dan proxy untuk semua aplikasi. Kata sandi itu dipakai sekali dan tidak disimpan. Untuk hal lain yang butuh `sudo`, panel menampilkan perintahnya dan Anda menjalankannya sendiri di Terminal.
