# Usage

Panel user guide, Indonesian (also shown inside the panel under Dokumentasi). English: USAGE.en.md.

---

# Pengenalan

MacPanel adalah panel web untuk mengelola Mac sebagai server pengembangan: website (nginx), versi PHP, database, runtime, worker dan cron, deploy, backup, dan pemantauan. Cara kerjanya meniru aaPanel/cPanel, tetapi berjalan native di macOS tanpa Docker.

## Cara mengakses
- Buka `https://panel.lab` dari perangkat yang tersambung ke jaringan privat (Tailscale). Dari jaringan lain alamat ini ditolak (403).
- Masuk dengan nama pengguna dan kata sandi, lalu kode 6 digit dari aplikasi autentikator (atau satu recovery code) bila 2FA akun Anda menyala.
- Centang **Percayai perangkat ini** bila ingin perangkat tersebut cukup memakai nama pengguna dan kata sandi selama 30 hari.
- Ponsel atau laptop baru menampilkan peringatan sertifikat? Lihat "Membuka situs dari iPhone atau iPad" di bab Website.

## Langkah pertama
Selama ada yang belum beres, kartu **Mulai di sini** di **Ringkasan**, di bawah status server, menampilkan langkah berikutnya beserta tombolnya. Contoh lengkap dari panel kosong sampai situs terbuka ada di bab Mulai cepat. Urutannya:
1. **PHP dan database.** Bila pemasang dijalankan tanpa paket yang disarankan, pasang PHP di menu **Runtime** dan mesin database di menu **Database**.
2. **Situs pertama.** Di menu **Website**, pakai **Tambah situs** untuk folder yang sudah ada, atau **Pasang cepat** untuk proyek Laravel, WordPress, Go, Python, atau Next.js baru. Alamatnya `https://<nama>.lab`.
3. **Database.** Di menu **Database**, tekan **Buat database**. Kata sandinya bisa ditulis langsung ke `.env` proyek.
4. **Backup.** Backup harian sudah terjadwal, tetapi disimpan di disk yang sama dengan datanya. Pilih disk eksternal di halaman **Backup**, dan pasang kunci `age` supaya `.env` dan kata sandi ikut tersimpan. Caranya ada di bab Backup.
5. **Ponsel dan laptop lain.** Sambungkan ke Tailscale, lalu percayai sertifikatnya seperti di bab Website.

## Peta menu
| Grup | Menu | Fungsi |
|---|---|---|
| Gambaran | Ringkasan | Status keseluruhan: CPU, memori, disk, jaringan, layanan |
| Gambaran | Pantau | Grafik 1 jam, 24 jam, 7 hari, suhu dan kipas, tekanan memori, kesehatan SSD, proses teratas, bandwidth |
| Gambaran | Analitik | Kunjungan ke semua situs: halaman dibuka, pengunjung, asal, negara, browser, dan bot; masa simpan log kunjungan |
| Kelola | Website | Tambah, jeda, hapus, dan atur situs |
| Kelola | Aplikasi | Layanan dan aplikasi opsional |
| Kelola | Database | MariaDB, MySQL, PostgreSQL, Redis |
| Kelola | Runtime | Versi PHP, ekstensi, Node, Go, Python |
| Kelola | Docker | Aplikasi siap pasang, container, proyek Compose, dan image (opsional, dipasang dari Aplikasi) |
| Kelola | Worker dan cron | Proses latar dan tugas terjadwal |
| Akses dan keamanan | Keamanan | Sesi aktif, riwayat login, perangkat tepercaya, perangkat yang boleh membuka panel |
| Akses dan keamanan | WAF | Permintaan mencurigakan, daftar blokir, dan aturan per situs |
| Akses dan keamanan | Pengguna | Akun panel: tambah, peran, nonaktifkan, reset, hapus (admin) |
| Akses dan keamanan | Aktivitas | Riwayat aksi |
| Sistem | Sistem | Firewall dan port, proses, ruang disk, memori, paket Homebrew, DNS, Tailscale, proxy |
| Sistem | Backup | Isi, jadwal, lokasi, uji pulih, daftar arsip, pembersihan, repo git yang belum terkirim, dan pulihkan dari backup (juga dari Mac lama) |
| Sistem | Pembaruan | Pembaruan versi baru, runtime, aplikasi, alat, dan pustaka, dengan rencana sebelum konfirmasi; pembaruan otomatis (bawaan mati); celah keamanan di paket proyek; masa dukungan versi yang terpasang |
| Sistem | Pengaturan | Nama panel, domain lokal, tampilan, notifikasi ponsel dan ringkasan mingguan, ambang peringatan, token API, kesehatan pemasangan, cara melepas MacPanel |
| Sistem | Dokumentasi | Halaman ini |

Tombol **Ciutkan** di bawah menu menyisakan ikonnya saja, supaya halamannya lebih lega. Nama menu muncul saat ikonnya disorot. Pilihan ini diingat di browser itu.

Versi MacPanel yang terpasang tertulis di bagian paling bawah menu, selama menunya tidak diciutkan. Klik untuk membuka kartu **Tentang MacPanel** di Pengaturan.

## Bilah atas

Di bagian atas setiap halaman ada, dari kiri ke kanan:
- **Cari** (`Ctrl K` atau `Cmd K`): lompat ke halaman, situs, layanan, database, tugas, atau dokumen.
- **Muat ulang** (ikon putar, pintasan **Shift+R**): meminta data terbaru untuk semua kartu di halaman yang sedang dibuka tanpa memuat ulang browser. Data lama tetap tampil sampai yang baru tiba; tooltip menyebut jam pembaruan terakhir. Hanya membaca ulang: aksi berat seperti hitung ulang pemakaian disk atau scan tetap lewat tombol masing-masing.
- **Peringatan** (lonceng): angka peringatan yang belum dibaca, merah bila ada yang penting. Klik membuka daftar bertab Semua, Penting, dan Perhatian; tiap baris membawa ke halaman terkait, dan tombol centang menandainya dibaca. **Riwayat** menampilkan peringatan 30 hari terakhir. Tanpa peringatan, daftar menampilkan "Semua normal".
- **Pekerjaan**: semua pekerjaan panel di latar belakang (pemasangan, pembaruan, penghapusan, backup). Angkanya menunjukkan berapa yang sedang antre atau berjalan. Klik membuka daftar bertab **Semua, Berjalan, Antre, Selesai, Gagal, Waktu habis** dengan jumlahnya; klik satu baris untuk melihat detail dan keluarannya. Pekerjaan terus berjalan di server walau tab ditutup atau halaman dimuat ulang. Rinciannya ada di bab Akun dan keamanan. Proses macOS (CPU dan memori) ada di **Sistem > Proses**.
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

Di atas daftar ada tab saringan beserta jumlahnya; tab yang kosong disembunyikan. Contohnya jenis situs di Website, grup layanan di Aplikasi, mesin di Database, dan umur di Backup. Saringan dan kolom cari bekerja bersamaan.

Tombol halaman bisa dipakai dengan keyboard: setelah sampai di halaman pertama atau terakhir, fokus berpindah ke tombol lawannya.

Di layar ponsel, tabel panjang (situs, backup, aktivitas, firewall) tampil sebagai kartu bertumpuk supaya tombol aksinya tidak tersembunyi di sisi kanan. Deretan tab yang lebih lebar dari layar bisa digeser; di komputer muncul panah kiri/kanan di ujungnya.

## Tata letak folder
Semua berada di bawah satu folder akar (bawaan `~/MacPanel`, dapat diganti dengan variabel lingkungan `MACPANEL_HOME`).

| Folder | Isi |
|---|---|
| `wwwroot/<situs>` | Berkas setiap situs |
| `server/` | Konfigurasi nginx, panel, skrip `macpanel`, aplikasi pendukung |
| `backup/` | Dump database dan arsip backup |
| `docs/` | Dokumentasi yang tampil di menu ini |

## Yang sengaja tidak ada
Terminal web dan pengelola berkas.

Panel tidak berjalan sebagai root. Beberapa fitur meminta kata sandi login Mac untuk satu langkah `sudo`: domain lokal, pengelola blokir port, Cloudflare WARP, DNS terenkripsi, dan proxy untuk semua aplikasi. Kata sandi itu dipakai sekali dan tidak disimpan. Untuk hal lain yang butuh `sudo`, panel menampilkan perintahnya dan Anda menjalankannya sendiri di Terminal.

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

# Website

Setiap situs dilayani nginx dan dapat diakses di `https://<nama>.lab` dengan sertifikat lokal. Berkasnya ada di `wwwroot/<nama>`.

## Menambah situs
Menu **Website** lalu **Tambah situs**. Pilih dari mana kodenya datang:
- **Folder baru**: panel membuat folder di `wwwroot` berisi satu halaman contoh. Hapus halaman itu, lalu taruh kode Anda di sana.
- **Folder yang ada**: pilih folder di `wwwroot` yang belum menjadi situs. Jenis proyek (Laravel, WordPress, PHP, statis, perlu di-build, atau aplikasi), folder yang dilayani, dan versi PHP dikenali sendiri; semuanya bisa Anda ubah.
- **Repositori Git**: panel mengklon kodenya lalu membuat situsnya. Lihat bagian berikutnya.
- **Aplikasi di port**: memberi alamat dan HTTPS pada aplikasi yang Anda jalankan sendiri di luar panel, misalnya container.

Nama situs hanya huruf kecil, angka, dan tanda hubung. Nama sistem (misalnya `panel`, `db`) tidak dapat dipakai.

Untuk situs yang membutuhkan `.htaccess`, centang **Layani dengan Apache** (Apache harus sudah dipasang dan menyala di menu Aplikasi).

## Situs dari repositori Git
Repositori publik memakai alamat `https://host/org/proyek`. Repositori privat memakai `git@host:org/proyek`. Alamat yang memuat kata sandi atau token ditolak.

Repositori privat butuh dua hal sebelum klon pertama. Dialognya memandu keduanya:

1. **Kunci deploy.** Tekan **Buat kunci deploy**, lalu tempel kunci publiknya di pengaturan repositori: **Settings > Deploy keys** di GitHub, **Settings > Repository > Deploy keys** di GitLab. Cukup akses baca. GitHub menolak satu kunci di dua repositori; untuk repositori kedua tekan **Buat kunci khusus situs ini**.
2. **Sidik jari server.** Cocokkan yang tampil dengan yang diumumkan penyedianya, lalu tekan **Terima sidik jari**. Untuk github.com dan gitlab.com panel sudah mencocokkannya. Bila suatu hari servernya memakai kunci lain, klon dan `git pull` berhenti sampai Anda menerima yang baru.

- Panel memakai kuncinya sendiri, bukan kunci SSH akun Mac Anda. Kunci privatnya disimpan di `~/.config/macminiops/deploy` dan tidak pernah ditampilkan.
- Klon berjalan di latar belakang, dan dihentikan bila lewat 20 menit atau 2 GB. Bila gagal, folder yang baru dibuat dibersihkan dan Anda bisa mencoba lagi dengan nama yang sama.
- Submodule dan berkas Git LFS tidak ikut diambil. Hook di repositori tidak dijalankan.
- Bila isinya aplikasi Go, Next.js, Node, atau Python, langkah **Siapkan aplikasi** terbuka sesudah klon selesai. Lihat bagian **Aplikasi Go, Next.js, Node, dan Python yang sudah ada**. Bila dialognya sudah Anda tutup, lanjutkan dari **Tambah situs > Folder yang ada**.
- Kode yang diklon dijalankan sebagai akun Mac Anda. Klon hanya repositori yang Anda percaya.

Repositori yang Anda klon sendiri lewat Terminal tetap memakai kunci SSH akun Mac Anda. Kartu **Kunci deploy** di tab Deploy memindahkannya ke kunci milik panel, atau mengembalikannya. Kunci deploy tidak ikut backup: sesudah pasang ulang, kartu itu meminta Anda membuat kunci baru dan menempelnya lagi di repositori.

## Menyiapkan proyek Laravel
Proyek Laravel yang baru diklon atau disalin belum bisa dibuka: belum ada `.env`, database, dan dependensinya. Kartu **Siapkan proyek Laravel** di tab Deploy menampilkan langkah yang sudah dan belum selesai, lalu mengerjakan sisanya: `.env` dari `.env.example`, database baru, `composer install`, `APP_KEY`, migrasi, dan `storage:link`.

- `.env` yang sudah ada tidak ditimpa. `APP_KEY` dan database yang sudah Anda isi tidak diganti.
- Database di server lain, misalnya karena `.env`-nya disalin dari produksi, tidak dimigrasi otomatis. Bila memang perlu, jalankan **php artisan migrate** di **Langkah deploy**.
- Bila sebuah langkah gagal, perbaiki sebabnya lalu tekan lagi. Langkah yang sudah selesai tidak diulang.
- Bila tampilannya memakai Vite, jalankan install dan build di **Langkah deploy** sesudahnya.

## Aplikasi Go, Next.js, Node, dan Python yang sudah ada
Aplikasi yang berjalan sebagai proses sendiri dipasang lewat **Tambah situs**. Pilih **Folder yang ada** lalu tekan **Lanjut**, atau klon dari **Repositori Git**. Langkah **Siapkan aplikasi** terbuka di dialog yang sama. Yang didukung: Go, Next.js, Python (FastAPI, Flask, Django), dan aplikasi Node lain seperti Express, NestJS, atau Nuxt.

Panel membaca isi foldernya tanpa menjalankan apa pun, lalu mengisi dialognya. Semua isian bisa Anda ubah:

| Isian | Keterangan |
|---|---|
| Jenis aplikasi dan versi | Versi yang bisa dipilih adalah yang terpasang di halaman **Runtime** |
| Perintah build | Kosongkan bila aplikasinya tidak perlu di-build |
| Perintah menjalankan | Aplikasi menerima nomor port lewat variabel `PORT`, atau tulis `{port}` di perintahnya |
| Port | Kosong berarti dipilihkan otomatis. Isi bila aplikasinya selalu memakai port yang sama |
| Database | Bisa dibuatkan yang baru. Kunci database yang dikenali di `.env` diisi otomatis |
| Isian .env | Diambil dari berkas contoh, misalnya `.env.example`. **Buat acak** mengisi rahasia milik aplikasi itu sendiri, seperti `SESSION_SECRET` |

Tekan **Pasang**. Panel memasang paketnya, menjalankan build, menjalankan aplikasinya sebagai worker, memeriksa bahwa aplikasinya menjawab, lalu membuat `https://<nama>.lab`. Sesudah itu situsnya sama dengan proyek dari **Pasang cepat**: tab Deploy, Cabang, dan .env berfungsi, dan menghapus situs ikut menghentikan aplikasinya.

- Yang sudah terisi di `.env` tidak diubah, dan isinya tidak ditampilkan. Dialognya hanya menyebut kunci yang ada di berkas contoh tetapi belum ada di `.env`.
- Isi `.env` tidak dicatat di riwayat pekerjaan maupun jejak audit.
- Migrasi database tidak dijalankan. Bila aplikasinya membutuhkannya, jalankan di tab Deploy sesudah situsnya jadi.
- Bila gagal, pesannya menyebut langkah yang gagal. Worker dan situs yang baru dibuat dibersihkan, tetapi kode Anda tetap ada. Perbaiki sebabnya, lalu tekan **Pasang** lagi, atau ulangi nanti dari **Folder yang ada**.
- Perintahnya dijalankan tanpa shell, jadi tanda seperti `&&`, `|`, dan `$` tidak bisa dipakai. Tulis sebagai skrip di `package.json`, lalu isi `npm run <nama skrip>`.
- Bila muncul peringatan bahwa aplikasinya menerima sambungan dari semua jaringan, perangkat lain di jaringan rumah bisa membukanya langsung lewat portnya. Ubah kodenya supaya mendengarkan di `127.0.0.1`.
- Aplikasinya berjalan sebagai akun Mac Anda. Pasang hanya kode yang Anda percaya.
- Proyek yang hanya memakai Yarn atau Bun, dan bahasa lain seperti Ruby atau Rust, belum didukung. Jalankan sendiri, lalu tambah situs dengan sumber **Aplikasi di port**.

## Pasang cepat
Tombol **Pasang cepat** membuat proyek Laravel atau WordPress lengkap: folder, database baru, berkas `.env` atau `wp-config.php`, dan situsnya. Anda dapat memilih MariaDB atau MySQL. Bila gagal di tengah, semua yang baru dibuat dibersihkan otomatis.

## Proyek baru Go, Python, dan Next.js
Di **Pasang cepat**, pilih **Go**, **Python**, atau **Next.js**. Panel membuat:
1. Folder proyek berisi kerangka aplikasi yang langsung jalan (Go: `net/http`; Python: virtualenv `.venv` dan `app.py`; Next.js: `create-next-app` dengan TypeScript, App Router, dan pnpm).
2. **Worker** (proses latar belakang di launchd) yang menjalankan aplikasi di `127.0.0.1` pada port yang dipilih otomatis (3100-3999) atau port yang Anda tentukan, dan hidup kembali bila mati, juga setelah Mac dimulai ulang dan Anda login.
3. Situs proxy `https://<nama>.lab` yang meneruskan ke port itu.

Versi runtime (Go, Python, Node) dapat dipilih; kosong berarti versi default dari menu **Runtime**. Aplikasi hanya mendengarkan `127.0.0.1`; satu-satunya jalur masuk adalah nginx. Bila langkah mana pun gagal (mis. build atau aplikasi tidak menjawab), folder, worker, dan situs yang baru dibuat dibersihkan otomatis.

Tab **Deploy** mengenali proyek ini, juga aplikasi yang dipasang dari folder yang ada: Go menjalankan `go build`, Python `pip install -r requirements.txt`, Next.js dan Node install dan build dengan pnpm atau npm, lalu **Mulai ulang aplikasi (worker)** menjalankan ulang workernya. Menghapus situs ikut menghentikan dan menghapus workernya. Log aplikasi ada di menu **Worker dan cron**.

Untuk proyek yang sudah ada, lihat **Aplikasi Go, Next.js, Node, dan Python yang sudah ada** di atas.

## Domain lokal (akhiran situs)

Semua situs memakai satu akhiran global, bawaannya `.lab`. Akhiran ini diatur di **Pengaturan > Domain** dan menjadi acuan nginx, sertifikat, DNS lokal, panel, dan teks panduan ini (di mana pun tertulis `.lab`, baca sebagai akhiran Anda).

Untuk menggantinya, tekan **Ganti akhiran** dan ikuti tiga langkah:

1. **Pilih.** Pilih saran (`.lab`, `.test`, `.internal`, `.home.arpa`) atau ketik sendiri. Panel langsung memberi penilaian: *Disarankan*, *Hati-hati* (perlu centang persetujuan), atau *Ditolak*. Ditolak bila akhiran dicadangkan sistem (`.local` bentrok dengan mDNS, `.localhost` hanya jalan di Mac ini) atau akhiran internet nyata/dipaksa HTTPS oleh browser (`.dev`, `.app`, `.com`, kode negara).
2. **Tinjau.** Tabel menampilkan nama baru setiap situs, apa yang ditulis ulang, berkas `.env` dan aplikasi Docker yang perlu Anda sesuaikan, serta nilai split DNS untuk Tailscale.
3. **Konfirmasi.** Ketik ulang akhiran barunya dan masukkan kata sandi sudo (dipakai sekali untuk dnsmasq dan `/etc/resolver`, tidak disimpan).

Yang terjadi: konfigurasi lama dicadangkan, sertifikat dibuat ulang, nginx dan dnsmasq ditulis ulang, lalu panel dimulai ulang sebentar. Selama **masa transisi** nama lama dan baru dilayani berdampingan sehingga perangkat yang belum siap tidak terkunci. Bila sesuatu gagal di tengah jalan, semua berkas dikembalikan otomatis.

Setelah masuk ke panel di alamat baru dan semua perangkat memakai akhiran baru, tekan **Selesaikan** untuk mematikan nama lama. Selama transisi belum selesai, **Batalkan** mengembalikan nama lama; bila panel tidak bisa dibuka, jalankan `macpanel domain rollback` di Terminal Mac. Pengaturan yang Anda ubah dan situs yang Anda buat selama transisi dipertahankan.

Yang tidak diubah otomatis, dan akan dilaporkan di akhir:

- **DNS Tailscale** untuk laptop dan ponsel: tambahkan split DNS di konsol admin Tailscale dengan nilai yang ditampilkan.
- Berkas `.env` proyek (mis. `APP_URL`): panel hanya menyebut nama berkas dan kuncinya, tanpa membaca atau menampilkan nilainya.
- **Aplikasi Docker** yang menyimpan nama domain: nama di berkas compose diganti, tetapi aplikasi perlu dimulai ulang.

Sesi login tidak berpindah antar domain, jadi masuk lagi di alamat baru.

## Membuka situs dari iPhone atau iPad
Sertifikat situs dibuat oleh CA lokal (mkcert) di Mac, jadi perangkat lain menampilkan peringatan sampai CA itu dipercaya. Cukup sekali per perangkat:

1. Sambungkan perangkat ke jaringan privat (Tailscale) dan pastikan Split DNS untuk `.lab` sudah diatur.
2. Di Terminal Mac, jalankan `mkcert -CAROOT` untuk melihat foldernya, lalu kirim berkas `rootCA.pem` ke perangkat, misalnya lewat AirDrop.
3. Di iPhone atau iPad, buka berkasnya, lalu pasang di **Settings > General > VPN & Device Management**.
4. Nyalakan kepercayaannya di **Settings > General > About > Certificate Trust Settings**. Tanpa langkah ini peringatan tetap muncul.

Jangan pernah membagikan `rootCA-key.pem` dari folder yang sama. Siapa pun yang memegangnya bisa membuat sertifikat palsu yang dipercaya semua perangkat Anda. Pasang hanya di perangkat milik Anda.

Agar panel terbuka seperti aplikasi, buka `https://panel.lab` di Safari, tekan **Bagikan**, lalu **Tambah ke Layar Utama**. Bila diminta, masuk sekali lagi di sana.

## Pengaturan per situs
Klik nama situs untuk membuka tab:
| Tab | Fungsi |
|---|---|
| Umum | Ketersediaan situs (lihat di bawah), versi PHP, folder atau port, preset routing (Laravel, WordPress, statis, SPA), batas upload, batas waktu baca, paksa HTTPS, gzip |
| Domain | Domain tambahan, maksimal 10. Nama `nama.lab` mendapat sertifikat lokal. Nama lain (mis. nama Tailscale Funnel) diterima tanpa sertifikat dan perlu persetujuan bahwa situs bisa terbuka ke publik, karena pembatas Tailscale tidak menahan lalu lintas Funnel |
| Akses | Kata sandi dasar (basic auth) dan batas IP |
| .env | Lihat dan ubah berkas `.env` (membutuhkan verifikasi ulang; 3 cadangan terakhir disimpan), dan bandingkan dengan `.env.example` |
| Trafik | Kunjungan hari ini sampai 1 tahun: halaman dibuka, pengunjung, asal, negara, browser, bot, galat, halaman terlambat dan yang gagal, dan permintaan terbaru. Semua situs sekaligus: menu **Analitik** |
| Deploy | Tarik kode dari git, composer, npm/pnpm, migrasi, cache Laravel, mulai ulang worker; juga riwayat dan pembatalan deploy, penyiapan Laravel, kunci deploy, dan webhook GitHub |
| Cabang | Salinan uji untuk mencoba sebuah cabang Git di alamat sendiri (lihat di bawah) |
| Rewrite | Aturan rewrite dan redirect |
| SSL | Masa berlaku sertifikat dan tombol **Terbitkan ulang sertifikat** |
| Publik | Akses publik lewat internet, dengan atau tanpa batas waktu (lihat di bawah) |
| Halaman | Mode perawatan dan halaman galat buatan sendiri (lihat di bawah) |
| Config nginx | Editor konfigurasi dengan riwayat versi dan uji sebelum diterapkan |
| Antrean | Job gagal dan error terakhir (hanya situs Laravel, hanya admin; lihat di bawah) |
| Log | Log akses dan error nginx, log aplikasinya, dan error PHP (lihat di bawah) |

Situs sistem tidak punya tab Deploy, Cabang, Publik, dan Halaman. Tombol **Kloning** ada di bagian atas halaman situs; tombol jeda ada di daftar situs.

Tab **Log** hanya menawarkan jenis yang dimiliki situs itu:
- **Akses nginx** dan **Error nginx** ada di semua situs, dan memuat juga kunjungan lewat alamat publiknya. Pemeriksaan rutin dari panel sendiri tidak ditampilkan.
- **Aplikasi** adalah berkas terbaru di `storage/logs` (Laravel) atau `wp-content/debug.log` (WordPress, bila `WP_DEBUG_LOG` menyala). Folder log yang berupa symlink ke luar folder proyek tidak dibuka.
- **PHP** memuat error PHP milik situs itu dari log versi PHP yang dipakainya.

Log akses tidak menyimpan kata sandi dan kunci yang ada di alamat. Nilai yang namanya seperti rahasia, misalnya `token`, `password`, `key`, atau `code`, ditulis `***`, begitu juga kunci sekali pakai di alamat seperti `/reset-password/...`. Alamat yang lebih panjang dari 1.000 huruf dipotong. Nama yang tidak lazim bisa terlewat, dan log error ditulis nginx apa adanya, jadi alamat lengkap masih bisa muncul di sana.

Log aplikasi dan PHP hanya terbuka untuk admin dan akun yang perannya boleh melihat situs itu, karena isinya bisa memuat data pengunjung. Kata sandi dan token yang dikenali disamarkan. Untuk Go, Next.js, Node, dan Python, lognya ada di **Worker dan cron**.

Tab **Antrean** muncul untuk situs Laravel:
- **Job gagal** menampilkan nama job, alasannya, dan kapan gagal, tanpa membuka isi datanya. **Coba lagi** memasukkannya kembali ke antrean, **Hapus** membuangnya dari daftar. Job yang mengirim email atau pembayaran bisa mengirimnya dua kali, jadi baca alasannya dulu.
- Di atasnya tertulis berapa job yang menunggu dan worker mana yang mengerjakannya. Tanpa worker, job tidak akan berjalan; buat di **Worker dan cron**.
- Dengan `QUEUE_CONNECTION=sync` tidak ada antrean: job berjalan langsung saat halaman dibuka.
- **Error terakhir di log aplikasi** menggabungkan error yang sama dan menghitungnya, dari berkas terbaru di `storage/logs`.
- Dari Terminal: `macpanel laravel queue show|retry|forget <situs> [id]`.

Situs Apache belum punya formulir di tab Umum, Domain, Akses, dan Rewrite. Atur lewat `.htaccess` di folder proyek. Untuk mengganti folder atau versi PHP-nya, hapus situsnya lalu tambahkan lagi dengan nama yang sama; folder proyek tidak ikut terhapus.

Konfigurasi yang gagal pada `nginx -t` tidak diterapkan.

## Ketersediaan situs
Panel memeriksa setiap situs tiap menit dan mencatat apakah situs itu menjawab. Hasilnya ada di kartu **Ketersediaan** di tab Umum, untuk 24 jam, 7 hari, 30 hari, atau 90 hari terakhir. Tidak ada yang perlu dinyalakan, dan catatannya disimpan 90 hari.

- Situs terhitung **mati** bila tidak menjawab atau membalas galat 5xx, sama dengan arti mati di daftar situs dan di Peringatan. Galat 4xx, misalnya situs yang meminta kata sandi, tetap terhitung hidup.
- **Gangguan** dimulai setelah dua pemeriksaan berturut-turut gagal, dan jam mulainya adalah kegagalan pertama. Satu kegagalan, misalnya saat nginx dimuat ulang, hanya mengurangi persentasenya.
- Persentase dibulatkan ke bawah, jadi 100% berarti tidak ada satu pun pemeriksaan yang gagal.
- **Tidak tercatat** berarti tidak ada pemeriksaan: Mac atau panel mati, situs dijeda, mode perawatan, atau situs menunggu Docker yang sedang dihentikan. Waktu itu tidak dihitung sebagai hidup maupun mati, dan gangguan yang sedang berjalan ditutup di pemeriksaan terakhirnya.
- Batang yang penuh berarti selalu menjawab, bagian bergaris di atasnya berarti ada yang gagal, dan batang pucat berarti tidak tercatat. Arahkan kursor ke batangnya untuk melihat angkanya.
- Yang diperiksa adalah halaman depan situs, dari Mac ini sendiri. Internet, DNS, dan Tailscale yang terputus tidak terlihat di sini. Pemeriksaan ini tidak ikut terhitung di Trafik, Analitik, dan WAF.
- Menghapus situs ikut menghapus catatannya.

## Mengkloning situs
**Kloning** menyalin folder proyek (tanpa `.git`, `node_modules`, dan log) ke situs baru dengan database baru yang terpisah. Centang **Salin juga isi database** bila datanya juga dibutuhkan.
- Kata sandi dasar dan batas IP situs asal tidak ikut disalin. Atur lagi di tab Akses.
- Bila panel tidak mengenali pengaturan database proyek, salinannya masih memakai database asal. Hasil kloningnya menyebutkan hal ini; ubah dulu sebelum salinannya dipakai.
- Hanya database utama yang dibuatkan salinannya. Koneksi database lain di `.env` (misalnya untuk log atau arsip) tetap menunjuk ke database situs asal; ubah dulu sebelum salinannya dipakai.
- Proyek Go, Python, dan Next.js belum bisa dikloning.

**Kunci layanan luar.** Supaya salinannya tidak mengirim email atau menagih pelanggan sungguhan, kunci ini dikosongkan di `.env` salinan:
- **Email**: server SMTP dan layanan seperti Mailgun, Postmark, dan Resend. Laravel diarahkan ke `MAIL_MAILER=log`, jadi emailnya hanya ditulis ke log. Email yang sudah menuju Mac ini (`127.0.0.1`, `localhost`, atau Mailpit) dibiarkan.
- **Pembayaran**: Midtrans, Xendit, Doku, Tripay, iPaymu, Duitku, Stripe, PayPal, dan sejenisnya.
- **Penyimpanan awan**: AWS dan layanan yang memakai S3, Cloudinary, Google Cloud, FTP, dan sejenisnya.
- **SMS, WhatsApp, dan pesan dorong**: Twilio, Fonnte, Wablas, Firebase, OneSignal, Pusher, bot Telegram, dan sejenisnya.

Berkas `.env` lain di proyek itu, misalnya `.env.production` dan `.env.local`, diperlakukan sama. `APP_KEY`, rahasia milik aplikasi sendiri, dan pengaturan biasa tidak berubah, dan `.env` situs asal tidak disentuh. Fitur yang memakai layanan itu akan gagal di salinan sampai Anda mengisi kunci uji di tab **.env**.

Setelah selesai, panel menampilkan nama kunci yang dikosongkan. Di bagian **Perlu Anda periksa** ada nama kunci yang tampak rahasia tetapi tidak dikenali kegunaannya; kunci itu masih aktif. Panel hanya menampilkan nama, tidak pernah isinya. Kunci yang ditulis langsung di dalam kode tidak bisa ditemukan panel.

Jadwal di dalam database MariaDB dan MySQL (EVENT) dibuat mati di salinan. Untuk menyalakan satu jadwal: `ALTER EVENT nama ENABLE;`.

**WordPress.** Kunci plugin email dan pembayaran tersimpan di database, jadi ikut tersalin dan masih aktif. Jadwal WordPress juga berjalan tanpa Anda membuka situsnya. Sebelum mencoba salinannya:
1. Tekan **Jeda** pada situs salinan di daftar situs.
2. Di folder proyek salinan, ganti nama `wp-content/plugins` menjadi `wp-content/plugins-mati`.
3. Aktifkan situsnya, masuk ke halaman admin salinan, lalu buka menu **Plugin**. WordPress mematikan semua plugin yang berkasnya tidak ditemukan.
4. Kembalikan nama foldernya menjadi `plugins`, lalu aktifkan hanya plugin yang Anda butuhkan. Begitu plugin pembayaran atau email diaktifkan, ganti kuncinya dengan kunci uji.

## Mencoba cabang di salinan uji (tab Cabang)
Salinan uji menjalankan satu cabang Git di alamatnya sendiri, misalnya `https://toko-fix-ongkir.lab`, dengan folder dan database terpisah. Situs aslinya tidak berubah. Pakai ini untuk mencoba perubahan sebelum digabung.

Tekan **Buat salinan** di tab **Cabang**, lalu pilih:
- **Cabang.** Yang tampil hanya cabang di repositori situs itu. Cabang dari fork tidak ditampilkan.
- **Isi database.** **Salin isi** membawa data yang sekarang, termasuk data pelanggan yang asli. **Mulai kosong** hanya membuat tabelnya lewat migrasi proyek; WordPress dimulai dari pemasangan awalnya. Database di server lain atau yang lebih dari 4 GB hanya bisa dimulai kosong.
- **Berkas unggahan.** Ikut disalin bila Anda menyalin isi databasenya, dan tidak bila Anda mulai kosong. Centangnya bisa diubah.

Situsnya bisa berupa Laravel, WordPress, PHP lain, statis, Go, Python, atau Next.js, asal memakai Git. Situs Apache dan situs dengan lebih dari satu database belum bisa. Paling banyak 5 salinan per situs dan 10 di Mac ini, dan pembuatannya ditolak bila disk bebas akan tersisa kurang dari 10 GB.

**Yang mati di setiap salinan**
- Kunci email, pembayaran, dan layanan luar lain di `.env` dikosongkan. Nama kuncinya ada di halaman salinan itu. Untuk mencobanya, isi kunci uji di tab **.env**.
- Jadwal dan antrean tidak dijalankan.
- Aplikasinya tidak bisa menghubungi internet, jadi kunci yang tersimpan di database atau di kode juga tidak berguna.

Pasang paket dan build memang butuh internet, dan ikut menjalankan kode dari cabang itu. Folder rumah Anda, situs lain, dan kata sandi yang disimpan MacPanel tetap tertutup, jadi paket privat dengan alamat `git@...` tidak bisa dipasang di salinan; pakai token. Yang masih terbaca di folder rumah hanya cache dan pengaturan pengelola paket, dan token itu ada di sana. Jadi buat salinan hanya dari cabang orang yang Anda percaya. Tautan (symlink) di sebuah cabang hanya disajikan bila menuju folder lain di cabang itu.

Di WordPress, menu dan halaman salinan memakai alamat salinannya. Tautan yang Anda tulis lengkap di dalam sebuah tulisan tetap menuju situs asal, jadi lihat alamat di browser sebelum mengubah sesuatu dari sana.

**Memperbarui**
- Push ke cabang yang sudah punya salinan memperbarui salinan itu. Ini bisa dimatikan dengan saklar **Perbarui otomatis**. Push ke cabang lain, pull request, dan fork tidak pernah membuat salinan baru.
- Ini memakai webhook situsnya, jadi cukup satu webhook di GitHub. Bila hanya salinan yang perlu mengikuti push, buat webhooknya di tab Deploy lalu hilangkan centang **Aktif**.
- Tombol **Perbarui** melakukan hal yang sama tanpa push. Langkahnya bisa diubah di **Langkah saat diperbarui**.
- Bila pembaruan gagal, kode dan database salinan kembali ke versi sebelumnya, dan sebabnya tampil di daftar.
- **Salin ulang isi** di halaman salinan mengganti database dan berkas unggahannya dengan isi situs asal yang sekarang.

**Halaman salinan.** Tekan **Kelola** untuk membukanya. Di sana salinannya juga bisa diperbarui dan dihapus. Isinya hanya yang berlaku untuk salinan: `.env`, trafik, alamat publik, dan log. Pengaturan lain mengikuti situs asalnya.
- **Sambungan keluar** (hanya admin) mengizinkan aplikasi di salinan itu menghubungi internet selama 1 jam, 8 jam, atau sampai dimatikan. Selama menyala, kunci asli di database atau di kode bekerja lagi, jadi email dan pembayaran sungguhan mungkin terkirim.
- **Alamat publik** (hanya admin) bekerja seperti di situs biasa. Bila salinannya berisi data atau berkas unggahan yang asli, halamannya menyebutkan itu dulu.

**Menghapus.** **Hapus** membuang folder dan database salinan secara permanen dan menutup alamat publiknya. Salinan yang 14 hari tidak dibuka dan tidak menerima push disebut di Peringatan; tekan **Tandai masih dipakai** untuk menundanya. Salinan tidak pernah dihapus sendiri.

Salinan tidak ikut backup, tidak diperiksa ketersediaannya, dan tidak dihitung di Analitik. Akun dengan hak **Salinan uji** bisa membuat, memperbarui, dan menghapus salinan dari situs yang dipilihkan untuknya. Isi databasenya hanya bisa ia salin bila admin memilihkan database itu untuknya di menu Pengguna; tanpa itu salinannya dimulai kosong.

## Menjeda dan menghapus
- **Jeda** mematikan situs untuk sementara tanpa menghapus berkasnya. Yang membuka alamatnya melihat halaman **Situs ini sedang dijeda**. Halaman situs yang dijeda punya tombol **Aktifkan** dan kartu **Hapus situs**. Tab **Trafik** dan **Log** tetap bisa dibuka; tab lain muncul lagi setelah situsnya aktif.
- **Hapus** menghapus konfigurasi, sertifikat, webhook, dan pengguna kata sandi dasarnya. Anda harus mengetik ulang nama situs.
- Salinan uji situs itu ikut dihapus, beserta folder dan databasenya. Dialognya menyebutkan satu per satu.
- Folder proyek dan databasenya tetap ada. Centang **Hapus juga foldernya** untuk ikut membuang foldernya: folder itu dipindah ke `backup/replaced`, dan bisa dikembalikan atau dihapus permanen di **Tambah situs > Folder yang ada**. Bila ruang disk tidak cukup untuk menyimpannya, dialognya menyebut bahwa folder itu langsung dihapus permanen.
- Folder yang masih dipakai situs lain, worker, atau cron, dan folder di luar `wwwroot`, tidak bisa ikut dihapus.
- Menjeda atau menghapus situs juga menutup akses publiknya. Alamat tetap milik situs yang dijeda terbuka lagi sendiri saat situsnya diaktifkan.
- Situs sistem tidak dapat dijeda atau dihapus.

## Halaman galat dan mode perawatan (tab Halaman)
Bila nginx sendiri yang menolak atau gagal, pengunjung melihat halaman yang menjelaskan apa yang terjadi: alamat tidak ada (404), akses ditutup (403), berkas terlalu besar (413), terlalu banyak permintaan (429), atau aplikasi tidak menjawab (502, 504). Bahasanya mengikuti browser pengunjung, Indonesia atau Inggris, dan warnanya mengikuti mode terang atau gelap perangkatnya. Halaman galat dari aplikasi sendiri, misalnya 404 Laravel, tidak diganti.

- Dari perangkat di Tailscale Anda, halaman itu juga menyebut sebabnya dan memuat tautan ke panel. Pengunjung dari internet tidak pernah melihat bagian ini.
- **Nomor permintaan** ada di tiap halaman, kecuali halaman situs yang dijeda: kunjungan ke sana tidak dicatat. Bila seorang pengunjung menyebutkannya, cari di **WAF > Ringkasan > Cari nomor permintaan** untuk tahu halaman mana yang ia buka dan mengapa ditolak.
- **Mode perawatan** menampilkan halaman **Situs ini sedang dalam perawatan** dengan teks Anda kepada pengunjung. Perangkat di Tailscale Anda, termasuk milik rekan, tetap membuka situsnya seperti biasa. Karena itu mode ini hanya terasa pada situs yang dibuka ke publik.
- **Halaman galat**: tekan **Ganti** untuk memakai HTML buatan sendiri untuk 403, 404, 502, atau 503. Gaya dan gambarnya harus ada di dalam HTML itu, maksimal 64 KB. `{site}`, `{code}`, dan `{request}` diisi otomatis. Halaman 502 juga dipakai untuk 504, dan 503 juga untuk mode perawatan.
- **Lihat** membuka halamannya seperti yang dilihat pengunjung, tanpa mengubah situsnya.
- `error_page` yang Anda tulis sendiri di tab konfigurasi tetap menang. Tulis sebelum `include` berkas `tailnet_only.conf`.

## Akses publik (tab Publik)
Tab **Publik** membuka satu situs ke internet lewat Cloudflare, untuk orang di luar jaringan privat Anda. Pasang dulu **Cloudflare Tunnel** dari halaman Aplikasi, lalu pilih jenis alamatnya:

| | Alamat sementara | Alamat tetap |
|---|---|---|
| Contoh | `https://kata-acak.trycloudflare.com` | `https://toko.contoh.com` |
| Cocok untuk | Uji coba | Dipakai terus |
| Yang dibutuhkan | Tidak ada | Domain sendiri di Cloudflare, diatur satu kali |
| Alamatnya | Berganti setiap dinyalakan | Tidak berganti |
| Batas waktu | 30 menit sampai 24 jam, atau tanpa batas | Tidak ada |

Yang berlaku untuk keduanya:
- Tanpa kata sandi, siapa pun yang tahu alamatnya bisa masuk. Bila isinya tidak untuk umum, pastikan aplikasinya punya login sendiri, atau nyalakan **Minta kata sandi di alamat publik** (lihat di bawah).
- **Yang bisa dilihat Cloudflare:** setiap kunjungan lewat alamat publik melewati Cloudflare, dan enkripsinya dibuka di sana. Jadi Cloudflare bisa membaca isinya, termasuk kata sandi yang diketik pengunjung. Kunjungan lewat Tailscale tidak melewati Cloudflare.
- **Selalu pakai https** menyala untuk setiap situs. Pengunjung yang membuka `http://` langsung dialihkan ke `https://` dengan alamat yang sama, sebelum kata sandi situs diminta. Bila dimatikan, alamat `http://` ikut terbuka dan kata sandi yang dikirim lewat sana bisa dibaca di jaringan pengunjung. Matikan hanya bila ada alat yang tidak bisa memakai https. Pilihan ini tersimpan walau alamatnya ditutup, dan bisa diatur sebelum situs dibuka. Alamat sementara selalu memakai https, karena Cloudflare sendiri yang mengalihkannya.
- Setiap situs punya listener lokal sendiri, jadi hanya situs itu yang terbuka. Situs sistem dan proxy ke layanan internal ditolak. Berkas tersembunyi (`.env`, `.git`) selalu ditolak.
- Kata sandi dasar, batas IP, dan WAF situs itu juga berlaku di alamat publiknya.
- Di alamat publik, yang dikirim pengunjung lewat formulir juga diperiksa. Awalnya yang mirip serangan hanya dicatat. Pengaturannya di kartu **Isi formulir** (lihat bab Akun dan keamanan).
- Satu situs memakai satu jenis alamat pada satu waktu. **Matikan sekarang** menutupnya kapan saja. Situs Apache belum didukung.
- Bila situsnya dibanjiri permintaan, nyalakan **Sedang diserang** di tab yang sama: browser pengunjung diperiksa dulu sebelum situs terbuka (lihat bab Akun dan keamanan).
- Semua alamat publik bisa ditutup sekaligus dengan **Mode darurat** di halaman WAF (lihat bab Akun dan keamanan).

### Pemeriksaan sebelum dibuka
Sebelum tombol buka, panel memeriksa situsnya dan menampilkan yang perlu diperbaiki beserta jalan keluarnya. Pemeriksaan ini hanya memberi saran: situsnya tetap bisa dibuka.

| Yang diperiksa | Mengapa penting |
|---|---|
| Mode debug menyala | Halaman galat bisa menampilkan kode dan kata sandi database |
| `APP_ENV` masih `local` | Sebagian paket membuka alat pengembangan |
| Situs memakai akun administrator database | Bila dibobol, semua database di Mac ini ikut terbuka |
| Berkas rahasia (`.env`, `.git`) bisa dibaca | Isinya kata sandi dan kode Anda |
| Berkas yang bisa diunduh siapa pun | Misalnya dump `.sql`, arsip `.zip`, `phpinfo.php`, atau Adminer yang tertinggal di folder situs. Arsip yang disebut di halaman, skrip, atau CSS situs itu sendiri tidak dihitung, karena memang bagian dari situsnya |
| Tampilan masih diambil dari `npm run dev` | Pengunjung melihat halaman tanpa gaya |
| WAF hanya mencatat, atau mati | Serangan tetap sampai ke aplikasi. Tombol **Ubah ke Blokir** ada di situ |
| Blokir otomatis mati | Penyerang bisa terus mencoba. Tombol **Nyalakan** ada di situ |
| Tanpa kata sandi | Hanya pemberitahuan; wajar untuk situs yang memang untuk umum |
| Situs belum terisolasi | Bila dibobol, kodenya bisa membaca berkas lain di Mac ini |

Yang sudah baik diringkas dalam satu baris. Yang tidak bisa diperiksa tidak disebut baik.

### Kata sandi hanya di alamat publik
Nyalakan **Minta kata sandi di alamat publik** bila situsnya hanya untuk orang tertentu, misalnya klien yang meninjau pekerjaan. Pengunjung dari internet diminta nama dan kata sandi, sedangkan alamat `.lab` tetap tanpa kata sandi.

- Bila belum ada pengguna, isi satu di tempat itu juga. Kata sandinya langsung diminta begitu pengguna disimpan. Penggunanya sama dengan yang ada di tab **Akses**.
- Layanan luar yang memanggil situs ini, misalnya webhook pembayaran, ikut diminta kata sandi. Jangan nyalakan untuk situs yang menerima panggilan seperti itu.
- Selama menyala, alamat publiknya selalu memakai https.
- Pilihan ini dan penggunanya ikut terbawa ke situs hasil kloning, salinan uji, dan situs yang dipulihkan dari backup.
- Situs yang sudah dikunci di tab **Akses** meminta kata sandi di semua alamat, jadi sakelar ini tidak diperlukan.

### Isolasi situs
Situs yang terbuka ke internet bisa dibobol lewat celah di kodenya atau di paket yang dipakainya. Tanpa isolasi, kode penyerang berjalan dengan hak akun Anda dan bisa membaca semua berkas Anda. Dengan isolasi, kode situs itu hanya bisa:

- membaca dan mengubah folder situsnya sendiri;
- memakai database, Redis, dan Mailpit yang tertulis di pengaturannya saat isolasi dinyalakan;
- menghubungi internet.

Berkas pribadi Anda, situs lain, panel, kunci SSH, Keychain, dan backup tertutup baginya. Ini berlaku untuk PHP, aplikasi, worker, cron, dan deploy situs itu.

**Kapan menyala**
- Sakelar **Isolasi situs ini** menyala dari awal saat Anda membuka situs. Situsnya dimulai ulang sebentar. Bila situsnya tidak bisa berjalan terisolasi, semuanya kembali seperti semula dan alamat publiknya tidak dibuka.
- Situs yang sudah terbuka sebelum MacPanel 1.15.0 tidak diubah sendiri. Nyalakan di kartu **Isolasi**, langsung atau dengan **Mulai percobaan**. Selama percobaan 7 hari, yang dibaca di luar foldernya dan sambungan ke program lain di Mac ini hanya dicatat. Menulis di luar foldernya, kunci SSH, Keychain, rahasia panel, dan backup sudah ditolak sejak awal. Sesudah 7 hari isolasinya berlaku penuh, atau lebih cepat bila Anda menekan **Akhiri percobaan**.
- Isolasi tetap menyala sesudah alamat publiknya ditutup, sampai Anda mematikannya.

**Bila ada yang ditolak.** Kartu **Isolasi** menampilkan program mana yang ditolak, saat membuka apa. **Izinkan** membuka satu folder atau satu port itu saja, dan **Cabut** menutupnya lagi. Kunci SSH, Keychain, rahasia panel, dan backup tidak pernah bisa diizinkan. Bila Anda memindahkan situsnya ke database atau Redis lain, izinkan port yang baru di sini.

**Yang berubah bagi situs terisolasi**
- Deploy tetap mengambil kode dengan kunci deploy. Pasang paket dan build ikut terisolasi, dengan internet terbuka. Karena itu paket privat dengan alamat `git@...` tidak bisa dipasang; pakai token.
- Tautan (symlink) di folder yang dilayani hanya disajikan bila menuju folder lain di proyek yang sama, seperti `public/storage` di Laravel. PHP di dalam folder tertaut itu tidak dijalankan.
- Saat situs yang memakai PostgreSQL pertama kali diisolasi, PostgreSQL di Mac ini mulai meminta kata sandi untuk replikasi. Bawaan Homebrew membiarkannya tanpa kata sandi, sehingga isi semua database bisa disalin. Pengaturan lamanya disimpan di samping `pg_hba.conf`. Bila Anda punya alat yang menyalin seluruh server lewat `127.0.0.1`, beri alat itu kata sandi.

**Batasnya**
- Isolasi memakai sandbox bawaan macOS. Setiap kali situsnya dimulai, MacPanel mencoba dulu apakah larangannya benar-benar berlaku, dan tidak menjalankan situs itu bila tidak. Belum pernah ada orang yang sengaja mencari jalan keluar dari isolasi ini, jadi anggap sebagai lapisan tambahan. Tetap perbarui situs dan paketnya.
- Isi situs itu sendiri tidak terlindungi: kode, `.env`, database, dan kunci layanan luar di dalamnya.
- Bila situsnya memakai akun administrator database, semua database di server itu ikut terbuka. Buat akun khusus di halaman Database.
- Redis di Mac ini dipakai bersama. Situs yang memakainya bisa membaca data Redis situs lain.
- Selama internet terbuka, kode situs juga bisa menghubungi perangkat di jaringan rumah dan Tailscale Anda, karena macOS hanya bisa membatasi port.
- Pasang paket dan build bisa menulis ke cache pengelola paket (npm, pnpm, Composer, Go) yang juga dipakai proyek lain.
- Situs Apache, situs di disk eksternal, dan aplikasi yang tidak dijalankan MacPanel belum bisa diisolasi. Situs statis tidak bisa diisolasi. Untuk pengunjung itu tidak perlu, karena tidak ada program yang berjalan. Tetapi build saat deploy menjalankan kode proyek dengan akun Mac Anda, tanpa isolasi, jadi deploy hanya kode yang Anda percaya.
- Situs yang menjalankan Chrome tanpa layar, misalnya untuk membuat PDF, mungkin tidak bisa berjalan terisolasi. Ini belum diuji.

### Alamat sementara
- Centang konfirmasi, pilih batas waktu, lalu **Buka ke publik**. Alamat acaknya muncul dan sudah bisa disalin.
- **Menunggu Cloudflare** berarti alamatnya sudah ada, tetapi Cloudflare belum mengumumkannya ke internet. Biasanya selesai dalam 15 menit, dan halamannya berubah sendiri. Batas waktu baru berjalan sesudah alamatnya terbuka. Jangan mematikan lalu membukanya lagi: alamatnya berganti dan penantiannya mengulang. Lakukan itu hanya bila sesudah 30 menit belum juga terbuka.
- Batas waktu bisa diubah selagi situs terbuka lewat **Ubah batas waktu**. Waktu baru dihitung dari sekarang dan alamatnya tidak berganti. Tunnel yang dibuka sebelum MacPanel 1.4.0 perlu dimatikan dan dibuka lagi sekali.
- Cloudflare menyediakannya untuk uji coba: tanpa jaminan selalu hidup, paling banyak 200 permintaan bersamaan, dan tanpa Server-Sent Events (SSE).
- Dengan batas waktu, akses mati sendiri saat waktunya habis dan tidak menyala lagi setelah Mac dimulai ulang.
- **Tanpa batas waktu** tetap terbuka sampai Anda mematikannya. Bila tunnel terputus, atau Mac dimulai ulang dan Anda sudah login, akses menyala lagi sendiri. Alamatnya selalu baru, dan panel menampilkannya di Peringatan selama sehari serta mengirimnya ke ponsel bila ntfy atau Telegram aktif.
- Jumlah situs yang bisa publik bersamaan tidak dibatasi (masing-masing satu proses `cloudflared`).

### Menyiapkan domain publik
Ini dilakukan satu kali oleh admin, di **Pengaturan > Domain**, kartu **Domain publik**. Satu MacPanel memakai satu domain.

1. Isi domain Anda, misalnya `contoh.com`, lalu **Simpan domain**. Panel memeriksa apakah domain itu sudah memakai Cloudflare.
2. Tekan **Mulai login Cloudflare**, lalu **Buka Cloudflare**. Login, pilih domain yang sama, dan tekan Authorize. Tautannya berlaku 15 menit; bila habis, mulai lagi.
3. Kembali ke panel. Halamannya berpindah sendiri setelah domain siap.

Catatan DNS yang sudah ada di domain Anda tidak pernah ditimpa. MacPanel hanya menambah catatan untuk alamat yang Anda buka, dan hanya menghapus catatan buatannya sendiri.

### Domain belum di Cloudflare
Kartu **Domain publik** menampilkan nameserver yang dipakai sekarang. Nameserver adalah layanan yang menyimpan semua alamat domain Anda, dan ini perlu dipindah ke Cloudflare:

1. Buat akun di `dash.cloudflare.com`, lalu tambahkan domain Anda dengan paket gratis.
2. Salin semua catatan DNS yang lama ke Cloudflare, terutama untuk email (MX dan TXT). Yang tertinggal akan berhenti bekerja, jadi bandingkan satu per satu.
3. Di tempat Anda membeli domain, ganti nameserver lama dengan dua nameserver dari Cloudflare.
4. Tunggu sampai perubahannya berlaku, bisa sampai 24 jam, lalu tekan **Periksa lagi**.

### Alamat tetap
1. Di tab **Publik** pada situsnya, pilih **Alamat tetap**.
2. Isi **Nama depan**. Bawaannya nama situs; `toko` menjadi `https://toko.contoh.com`. Pakai huruf kecil, angka, dan tanda hubung, tanpa titik.
3. Centang konfirmasi, lalu **Buka alamat tetap**. Setelah baru dibuka, alamatnya bisa butuh sebentar sebelum terbuka di semua perangkat.

- Situs lain dibuka dengan cara yang sama dan nama depan lain. Domainnya tidak perlu diatur lagi. Daftar situs yang terbuka ada di **Pengaturan > Domain publik**.
- Nama yang sudah dipakai catatan DNS lain ditolak. Pilih nama lain.
- Alamat tetap terbuka sampai Anda mematikannya. Setelah Mac dimulai ulang dan Anda login, alamat yang sama menyala lagi.
- Membuka alamat tetap menutup alamat sementara situs itu. Sebaliknya tidak: matikan dulu alamat tetapnya.
- WAF awalnya hanya mencatat serangan. Untuk situs yang terbuka terus, ubah ke mode blokir di **WAF > Per situs**.

### Menutup dan memutuskan
- **Matikan sekarang** di tab Publik menutup satu situs dan menghapus catatan DNS-nya.
- **Putuskan** di **Pengaturan > Domain publik** menutup semua alamat tetap dan webhook GitHub, lalu membuang login Cloudflare dari Mac ini. Anda harus mengetik ulang nama domainnya. Situsnya sendiri tidak dihapus.
- Bila sebuah catatan DNS tidak bisa dihapus otomatis, panel menyebut namanya. Alamat itu hanya menampilkan galat sampai Anda menghapusnya: buka `dash.cloudflare.com`, pilih domainnya, buka DNS, lalu hapus barisnya.

## Deploy yang gagal kembali sendiri
Sebelum mengubah apa pun, deploy mencatat commit yang sedang dipakai dan menyalin yang tidak disimpan git: `vendor`, `node_modules`, dan hasil build. Di disk APFS salinan ini langsung jadi dan hampir tidak memakan tempat.

Bila satu langkah gagal, atau situs yang tadinya menjawab menjadi galat 5xx sesudah deploy, kode dan hasil build kembali ke versi sebelumnya lalu FPM dan workernya dimulai ulang. Ini berlaku juga untuk deploy lewat webhook.

- **Riwayat deploy** di tab Deploy menampilkan 20 deploy terakhir. Lima yang terbaru bisa dibatalkan dengan **Batalkan deploy ini**; deploy sesudahnya ikut dibatalkan. Pembatalan itu sendiri bisa dibatalkan lagi.
- **Database** disalin sebelum migrasi baru dijalankan, tetapi tidak pernah kembali sendiri, karena data yang masuk sesudahnya akan hilang. Pakai **Kembalikan database** bila memang perlu; isi yang sekarang disimpan dulu. Bila salinannya gagal dibuat, migrasi tidak dijalankan.
- Database yang tidak dibuat lewat panel, atau yang ada di server lain, tidak disalin. Log deploy menyebutkannya.
- Akun dengan hak **Deploy** bisa menjalankan migrasi bila database situs itu dipilihkan untuknya di menu Pengguna, atau bila akun di `.env` situs itu memang bisa membuka databasenya. Selain itu deploy dengan migrasi ditolak sebelum ada yang berubah. **Kembalikan database** hanya untuk database yang dipilihkan.
- Perubahan yang belum di-commit di folder proyek dipertahankan. Bila perubahan itu bentrok dengan versi lama, kode tidak dikembalikan dan riwayat menampilkan **Gagal, belum dikembalikan**.
- Sesudah Anda membuat commit sendiri di folder situs, deploy lama tidak bisa dibatalkan dari panel, supaya commit itu tidak hilang.

## Webhook deploy (GitHub)
Dengan webhook, setiap push ke branch pilihan Anda menjalankan langkah deploy yang sudah Anda tentukan.

1. Di tab Deploy, pilih branch dan langkahnya, lalu tekan **Aktifkan webhook**. Salin secret-nya; ia hanya ditampilkan satu kali.
2. Nyalakan **Webhook GitHub** di **Pengaturan > Domain publik**, satu kali untuk semua situs. Ini butuh domain publik (lihat **Menyiapkan domain publik** di atas). Hanya penerima webhook yang terbuka ke internet; panel tidak ikut.
3. Di GitHub buka Settings, Webhooks, Add webhook. Isi Payload URL dengan alamat yang tampil di tab Deploy, misalnya `https://hook.contoh.com/hook/toko`, pilih `application/json`, lalu isi secret tadi.

- Tanpa domain publik, penerimanya hanya mendengarkan di `127.0.0.1:9101`. Anda masih bisa membuka port itu sendiri dengan cara lain, misalnya Tailscale Funnel; buka hanya port itu.
- Tanda tangan setiap permintaan diperiksa. Yang tidak sah dijawab 404, lalu 429 setelah 5 kali dalam 15 menit. Yang sah selalu diterima.
- Push yang datang saat deploy sedang berjalan dijalankan sekali sesudahnya. Push yang belum selesai saat panel dimulai ulang dilanjutkan, selama belum lewat 24 jam.
- Push ke situs yang dijeda tidak dijalankan.
- Webhook yang sama memperbarui salinan uji di tab **Cabang**.
- Worker antrean Laravel tetap menjalankan kode lama sampai diberi tahu. Sertakan langkah `php artisan queue:restart`; panel mencentangnya sendiri bila proyek ini punya worker antrean.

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

# Backup

## Isi backup
Setiap backup berisi:

- berkas semua situs (`wwwroot`);
- dump seluruh database MariaDB, MySQL, dan PostgreSQL. Mesin yang belum dipasang dilewati; mesin yang sedang mati tidak ikut (lihat "Jadwal dan retensi");
- dump database dari container PostgreSQL aplikasi Docker (nama berakhiran `-postgres-N`), bila Docker sedang berjalan. Bila Docker mati padahal datanya mungkin berubah sejak backup terakhir yang memuatnya, backup ditandai **Sebagian** dengan nama aplikasinya;
- berkas konfigurasi pribadi (dotfiles) dan kunci publik SSH;
- folder tambahan yang Anda pilih sendiri (`folders.tar.gz`, lihat di bawah);
- salinan database panel;
- `manifest.json`: daftar paket Homebrew, runtime, ekstensi PHP, layanan, situs, dan worker;
- `config.tar.gz`: php.ini, pool PHP, my.cnf, dnsmasq, dan LaunchAgent. Berkas konfigurasi yang tampak memuat rahasia tidak ikut dan namanya disebut di manifest;
- `SHA256SUMS`: daftar kontrol untuk memeriksa keutuhan.

Yang sengaja tidak ikut: salinan uji dari tab Cabang, kunci privat SSH, kunci deploy Git, kunci enkripsi TOTP, CA sertifikat, volume Docker, serta log dan berkas sementara situs terisolasi. Cara memulihkan ada di bab Pasang ulang.

## Folder tambahan
MacPanel dan `~/Developer` selalu ikut. Untuk folder lain, misalnya `~/Documents/kerja`, buka tab **Isi dan jadwal**, kartu **Folder tambahan**, lalu **Tambah folder**. Folder itu ikut mulai backup berikutnya.

- Paling banyak 20 folder, semuanya di dalam folder rumah. Folder sistem, folder tersembunyi, dan `Library` ditolak karena bisa memuat kunci dan kata sandi.
- Aturannya sama dengan situs: `node_modules` dan hasil build dilewati, sedangkan `.env` hanya masuk ke arsip rahasia yang terenkripsi.
- Tiap backup menyalin seluruh isinya lagi. Kartu itu menyebut ukuran per backup dan paling banyak berapa untuk semua backup yang disimpan, termasuk dua backup sebelum pembaruan.
- Untuk `Documents`, `Desktop`, dan `Downloads`, macOS bertanya sekali di layar Mac apakah panel boleh membacanya.
- Folder yang dipindah atau diganti namanya ditandai **Tidak ikut**. Backup tetap berjalan dan menyebutnya di log.
- Mengambilnya kembali: **Jelajahi** pada barisnya di daftar backup, lalu pilih **Folder tambahan**.
- Dari Terminal: `macpanel backup folders list`, `macpanel backup folders add ~/Documents/kerja`, `macpanel backup folders remove ~/Documents/kerja`.

## Uji pulih otomatis
Checksum yang cocok hanya berarti berkasnya tidak berubah. Kartu **Uji pulih** di tab **Status** membuktikan lebih dari itu: backup dipulihkan sungguhan ke tempat sementara di Mac ini, isinya dihitung, lalu semuanya dibuang.

- Tiap situs dibongkar dan berkasnya dihitung. Tiap dump dimuat ke server database baru yang terpisah, lalu database dan tabelnya dicocokkan dengan isi dump. Database panel dibuka dan diperiksa. Situs dan database yang sedang dipakai tidak disentuh.
- Berjalan sendiri setelah backup terjadwal, tiap 7 hari. Jaraknya bisa diganti menjadi 14 atau 30 hari, atau dimatikan. **Uji backup terbaru** menjalankannya sekarang.
- Yang tidak bisa dibuktikan disebut apa adanya: arsip rahasia butuh kunci `age` milik Anda, dan dump aplikasi Docker hanya diperiksa keutuhannya.
- Bila ada bagian yang gagal, muncul peringatan penting. Backup berikutnya langsung diuji lagi.
- Butuh ruang kosong sementara sebesar isi backup. Bila kurang, atau disk backup terlepas di tengah jalan, uji berhenti dan alasannya tampil di kartu. Itu tidak dihitung sebagai backup yang gagal.
- Dari Terminal: `macpanel restore drill`, dan `macpanel restore drill --every 14` untuk jaraknya (0 = mati).

## Rahasia terenkripsi (opsional, sangat disarankan)
Berkas `.env` situs, data 9Router, `db.env`, `redis.env`, kredensial database per proyek, dan koneksi proxy **tidak** ikut dalam teks biasa. Bila Anda memberi **kunci publik** `age`, semuanya dibungkus dalam satu berkas `secrets.tar.gz.age` yang hanya bisa dibuka pemegang kunci privatnya. Atur di halaman Backup, tab **Isi dan jadwal**, kartu **Rahasia di backup**:

1. Di komputer lain (bukan Mac ini), pasang `age`, lalu jalankan `age-keygen -o kunci-backup.txt`. Simpan isi berkas itu di pengelola kata sandi atau tempat aman lain di luar Mac ini. Itu kunci privatnya: jangan kirim isinya ke siapa pun, termasuk ke chat.
2. Salin baris `Public key: age1...` (kunci publik aman dibagikan), tempel di kartu itu, lalu tekan **Simpan kunci**. Kunci privat yang salah tempel ditolak di browser dan tidak pernah dikirim. Kunci publik yang hurufnya hilang atau berubah juga ditolak.
3. Bila program `age` belum ada di Mac ini, kartu itu menawarkan **Pasang age**. Sampai terpasang, rahasia tidak ikut backup.
4. Tekan **Jalankan backup sekarang**. Backup yang sudah ada tetap tanpa rahasia.

Setelah aktif:
- **Ganti kunci**: backup yang sudah ada tetap terkunci dengan kunci lama. Simpan kunci privat yang lama selama backup itu masih Anda simpan.
- **Matikan**: backup berikutnya tidak memuat rahasia. Backup yang sudah ada tidak berubah.
- **Memulihkan**: halaman **Pulihkan dari backup** menerima kunci privatnya. Dari Terminal: `age -d -i kunci-backup.txt secrets.tar.gz.age | tar -xzf - -C ~`.
- Opsional: simpan juga salinan kunci privat di Keychain Mac agar pemulihan cepat, lalu baca lewat `security find-generic-password -s nama-layanan -w | age -d -i - secrets.tar.gz.age | tar -xzf - -C ~`. Salinan di Keychain tidak menggantikan salinan offline: bila Mac rusak, Keychain ikut hilang.
- Dari Terminal: `macpanel backup dest set --age-recipient age1...` (teks kosong mematikannya) dan `macpanel backup dest install-age`.

Tanpa kunci publik, langkah ini dilewati dengan pesan jelas di log; tidak ada rahasia yang disimpan dalam teks biasa.

## Lokasi backup (satu lokasi, bisa dipilih)
Backup ditulis ke **satu lokasi** dalam satu waktu. Di tab **Isi dan jadwal**, kartu **Lokasi backup**, Anda memilih antara disk internal dan disk eksternal apa pun yang sedang terpasang. Daftar diambil dari sistem (bukan daftar tetap), lengkap dengan format dan sisa ruangnya, jadi disk baru muncul sendiri.

- **Disk internal bukan backup sungguhan**: bila Mac rusak atau hilang, backup ikut hilang. Panel memberi peringatan saat Anda memilihnya. Pilih disk eksternal bila ada.
- **Format exFAT, FAT, dan NTFS tidak punya izin berkas.** Backup berisi dump database, jadi siapa pun yang mencolok disk itu ke komputer lain bisa membacanya. Panel memperingatkan format ini. APFS (sebaiknya terenkripsi) lebih aman.
- Disk eksternal menyimpan backup di folder `macmini-backup/<tanggal-jam>/`. Panel menyusun backup di disk internal, menyalinnya ke disk, **memverifikasi checksum**, baru menganggapnya selesai.
- **Nama disk bukan penanda.** Folder `macmini-backup` dibuat saat Anda memilih disk itu, dan backup hanya ditulis bila folder itu ada. Disk lain yang kebetulan bernama sama tidak akan ditulisi. Bila disknya baru diformat ulang, pilih lokasinya lagi (disk internal dulu, lalu disk itu).
- **Disk dicabut**: barisnya tetap ada di daftar dengan label *Tidak ditemukan*, dan tombol Jelajahi/pilih dinonaktifkan. Ringkasan menampilkan peringatan lokasi tidak ditemukan. Saat jadwal tiba dan disk tidak ada, backup **dilewati dengan peringatan** (bukan gagal diam-diam) dan berjalan sendiri begitu disk dicolok, hanya bila memang sudah waktunya. `macpanel backup run` manual gagal dengan pesan jelas.
- **Mengganti lokasi** tidak memindahkan backup lama: backup lama tetap di tempatnya dan tetap tampil di daftar dengan lokasinya. Pilih backup lalu **Pindahkan ke lokasi yang dipakai** untuk membawanya: tiap backup disalin, checksum diverifikasi, baru aslinya dihapus (gagal verifikasi = aslinya tetap).
- Backup yang sama bisa ada di dua disk. Tiap salinan punya barisnya sendiri, lalu dihapus atau dipindah sendiri-sendiri.
- Retensi (jumlah dan umur) hanya berlaku di lokasi yang dipakai. Backup di lokasi lama tidak dipangkas otomatis; hapus manual bila perlu.
- Memilih lokasi **mematikan salinan offsite lama** (di bawah): modelnya kini satu lokasi.
- Dari Terminal: `macpanel backup loc list` (JSON), `macpanel backup loc set --loc internal` atau `--loc "/Volumes/<disk>"`, `macpanel backup loc move --names <tanggal-jam> ...`. Bila backup itu ada di dua disk, sebutkan salinan yang dimaksud: `--from` untuk memindah, `--loc` untuk `macpanel backup delete`. Disk lama yang tidak dipakai lagi: tombol **Hapus dari daftar** (atau `macpanel backup loc forget --loc "/Volumes/<disk>"`) menghapusnya dari daftar tanpa menyentuh isi disk; hanya untuk disk yang tidak terpasang dan bukan lokasi aktif.

## Salinan offsite lama (disk eksternal)
Bagian ini berlaku bila Anda belum memilih lokasi di kartu **Lokasi backup**. Memilih lokasi mematikan salinan offsite ini. Salinan di disk yang sama bukan backup sungguhan. Atur tujuan di disk eksternal:

- `macpanel backup dest set --dir "/Volumes/<nama disk>/<folder>"` (folder harus sudah ada dan bisa ditulis).
- Setiap backup lalu disalin ke `macmini-backup/<tanggal-jam>/` di disk itu, **diverifikasi dengan checksum**, dan jumlahnya mengikuti retensi lokal. `macpanel backup dest status` menampilkan hasil terakhir.
- Panel baru menyatakan offsite aman bila salinan terakhir lolos verifikasi, berumur kurang dari 14 hari, dan masih ada di disk. Bila disk belum dicolok atau penyalinan gagal, muncul **peringatan** di panel, bukan diam-diam.

## Jadwal dan retensi
- Backup otomatis dijalankan oleh launchd. Di tab **Isi dan jadwal** Anda bisa mengatur jam, **interval (1 sampai 30 hari)**, retensi, dan **mematikan backup otomatis** sama sekali bila disk terasa penuh. Saat dimatikan tidak ada salinan baru sampai dinyalakan lagi atau "Jalankan sekarang" ditekan; backup manual tetap berjalan.
- Backup yang terlewat karena Mac mati dikejar sekali, sekitar lima menit setelah login.
- **Backup sebagian.** Mesin database yang sedang mati atau tidak bisa dibaca tidak membatalkan backup. Situs dan database lain tetap disimpan, dan backup itu ditandai **Sebagian** beserta nama yang tidak ikut. Nyalakan yang disebut di sana: mesin database di **Aplikasi**, aplikasi Docker di **Docker**. Peringatannya hilang setelah ada backup yang lengkap. Di Terminal kode keluarnya 3. Bila berkas situs tidak bisa disimpan, seluruh backup gagal.
- Dari Terminal: `macpanel backup config set --time 02:30 --keep 7 --every-days 2` (interval) dan `--enabled no` (matikan). `macpanel backup run` selalu menjalankan backup walau jadwal mati.
- Retensi menurut jumlah arsip dan umurnya. Arsip terbaru tidak pernah dihapus, begitu juga arsip terakhir yang masih memuat sebuah mesin database atau database aplikasi Docker. Jadi selama sebuah database dibiarkan mati, jumlah arsip bisa melebihi batasnya. Selama mesin atau aplikasi itu masih terpasang, arsip tersebut juga tidak bisa dihapus manual sampai ada backup baru yang memuatnya.
- **Backup sebelum pembaruan.** Memasang pembaruan membuat backup lebih dulu. Di daftar, backup itu berlabel **Sebelum pembaruan**. Jumlahnya dihitung sendiri: dua yang terbaru disimpan, jadi backup terjadwal dan backup manual tidak tergeser. Batas umur tetap berlaku. Backup ini juga tidak menggantikan backup terjadwal: jadwal tetap berjalan pada waktunya.
- Peringatan "backup terakhir sudah lama" mengikuti jadwal: harian 36 jam, tiap N hari = N hari ditambah 12 jam. Bila hanya ada backup sebelum pembaruan yang baru, peringatannya "Backup terjadwal terlambat".

## Halaman Backup
| Tab | Isi |
|---|---|
| Status | Backup terakhir, uji pulih, dan daftar backup |
| Isi dan jadwal | Lokasi, folder tambahan, rahasia, jadwal, dan retensi |
| Bersihkan | Hapus backup lama, dump, dan hasil ekstrak |
| Repo git | Commit yang belum terkirim ke server |

- Kartu **Backup terakhir** menyebut kapan dan di disk mana backup terakhir dibuat, jadwalnya, dan apakah `.env` dan kata sandi ikut. Keadaannya **Bisa dibaca**, **Terlambat**, **Sebagian**, **Disk tidak terpasang**, atau **Satu disk dengan datanya**.
- Lihat daftar arsip dan ukurannya.
- **Bersihkan**: hapus per pilihan atau otomatis menurut retensi, dengan pratinjau sebelum dijalankan. Bila daftarnya berubah sejak pratinjau, tidak ada yang dihapus dan pratinjaunya diminta ulang. Hanya berkas berpola dump atau ekstrak yang dihapus.
- **Pulihkan dari backup**: untuk mengembalikan satu situs (lihat di bawah) atau pindah ke Mac baru (langkahnya ada di bab Pasang ulang). Disk yang belum terhubung disebut namanya. **Periksa backup** hanya membaca, jadi aman dipakai untuk menguji backup Anda.

### Repo git: commit yang belum terkirim
Tab **Repo git** menampilkan proyek yang punya commit, perubahan, atau stash yang hanya ada di Mac ini. Panel memeriksa folder situs, `~/Developer`, dan folder tambahan di backup, beberapa kali sehari. Ia hanya membaca data git di Mac ini: tidak menghubungi server dan tidak mengirim apa pun.

- Commit yang menunggu lebih dari 7 hari muncul di **Peringatan**. Untuk repo yang memang dibiarkan, tekan **Jangan ingatkan**.
- **Hanya di Mac ini** berarti repo itu belum punya alamat server.
- Mengirimnya tetap Anda lakukan sendiri, dengan `git push` atau dari editor.
- Dari Terminal: `macpanel repos scan`.

### Mengembalikan satu situs atau database
Untuk situs yang rusak atau data yang terhapus, di Mac yang sama:

1. Buka **Pulihkan dari backup**, pilih backup dari sebelum kerusakan, lalu tekan **Periksa backup**. Kunci backup tidak diperlukan.
2. Situs dan database yang sudah ada bertanda **Sudah ada di Mac ini** dan tidak tercentang. Centang hanya yang ingin diganti. Untuk mengembalikan kode dan datanya ke waktu yang sama, centang situs dan databasenya.
3. Tekan **Lihat rencana**, baca, lalu **Pulihkan**.

- **Versi yang sekarang selalu disimpan dulu.** Folder situsnya dipindah ke `backup/replaced/`, databasenya di-dump ke `backup/db/`. Bila gagal di tengah jalan, semuanya dipasang lagi.
- **Yang tetap seperti sekarang**: berkas `.env`, alamat dan pengaturan situs, versi PHP, serta pengguna dan kata sandi database.
- **Yang tidak ikut**: berkas dan data yang masuk sesudah backup itu dibuat. Semuanya masih ada di versi yang disimpan.
- `node_modules` dan hasil build tidak ada di backup. Keduanya dibuat lagi, atau diambil dari versi sekarang bila langkah paket dan build dimatikan.
- Worker dan cron situs itu dijeda selama proses, lalu dinyalakan lagi.
- Situs yang berjalan di Docker, dan database yang dibuat di luar panel, tidak bisa diganti dari sini. Alasannya tampil di barisnya.

Kartu **Versi yang disimpan** di halaman yang sama memasang kembali versi sebelumnya dengan tombol **Kembalikan**. Kedua versi bertukar tempat, jadi bisa diulang. Hapus bila sudah tidak diperlukan: folder situs yang besar memakai ruang disk.

### Menjelajahi isi arsip
**Jelajahi** membuka isi sebuah arsip. Berkas atau folder yang Anda ekstrak masuk ke `backup/restore/` di **Mac**, bukan di komputer yang Anda pakai untuk membuka panel. Berkas aslinya tidak ditimpa.

- Bagian atas jendela menyebut di disk mana arsip berada, jalur lengkapnya (dengan tombol salin), ukuran, dan jumlah berkas.
- Tiap baris menampilkan ukuran dan tanggal ubah. Ukuran folder adalah jumlah semua isinya. Klik jalur di atas daftar untuk naik tingkat.
- Pembacaan pertama sebuah arsip besar butuh beberapa detik karena isinya diindeks. Sesudahnya setiap folder terbuka seketika.
- Nama dengan titik koma, tanda dolar, backtick, pipa, kurung sudut, garis miring terbalik, tanda kutip ganda, bintang, atau tanda tanya ditampilkan tetapi tidak bisa diekstrak. Nama dengan tanda kurung, kurung siku, atau `%` (misalnya folder `(main)` atau `[id]`) bisa.
- Berkas `._nama` (metadata macOS) disembunyikan dari daftar, tetapi tetap ikut saat folder induknya diekstrak.

## Penting
Bila lokasi backup adalah disk internal, backup disimpan di disk yang sama dengan data. Itu melindungi dari salah hapus, tetapi **bukan** dari kerusakan disk atau kehilangan perangkat. Pilih disk eksternal di kartu **Lokasi backup**, dan biarkan **Uji pulih** menyala. Pemulihan ke Mac lain tetap perlu Anda coba sendiri.

# Aplikasi dan layanan

Menu **Aplikasi** memeriksa setiap layanan langsung ke port atau socketnya, bukan dari catatan, sehingga statusnya mencerminkan keadaan nyata.

## Layanan inti
nginx, PHP-FPM (tiap versi), MariaDB, MySQL, PostgreSQL, Redis, dan dnsmasq (DNS untuk domain `.lab`). Tersedia tombol mulai, hentikan, mulai ulang, dan lihat log. MariaDB, MySQL, PostgreSQL, dan Redis yang belum ada punya tombol **Pasang** (lihat bab Database).

**Hentikan** berarti tetap mati, juga setelah Mac dimulai ulang, sampai Anda menekan **Mulai**. Menyimpan pengaturan dan memperbarui paket tidak menyalakan layanan yang Anda hentikan. Layanan yang Anda hentikan berstatus **Dimatikan** dan tidak memunculkan peringatan; layanan inti yang mati sendiri tetap diperingatkan, juga ke ponsel. Docker punya sakelar **Nyala otomatis** sendiri.

Panel sendiri tidak dapat dihentikan dari panel, dan dnsmasq (berjalan sebagai root) hanya ditampilkan; pengaturannya ada di **Sistem > DNS**.

## Aplikasi yang dipasang sendiri
Tiga aplikasi ini didukung panel, tetapi installer MacPanel tidak memasangnya. Setelah ada, Uptime Kuma dan Netdata bisa dimulai dan dihentikan dari halaman ini.
| Aplikasi | Alamat | Fungsi |
|---|---|---|
| Adminer | `db.lab` | Antarmuka web database |
| Uptime Kuma | `kuma.lab` | Pemantau uptime; juga tersedia di katalog aplikasi Docker |
| Netdata | - | Sumber cadangan untuk suhu. Paket Homebrew-nya tidak punya dashboard; grafik ada di halaman Pantau |

## Aplikasi opsional
Tombol **Pasang** memasang aplikasinya. Yang punya halaman web dibuka lewat nginx di alamat `<nama>.lab`:
| Aplikasi | Fungsi |
|---|---|
| Mailpit | Menangkap email uji coba (SMTP `127.0.0.1:1025`) |
| Memcached | Cache memori |
| 9Router | Router dan proxy model AI |
| Apache | Web server untuk situs yang butuh `.htaccess` (lihat di bawah) |
| Cloudflare Tunnel | Akses publik per situs (lihat di bawah) |
| Docker (Colima) | Container dan katalog aplikasi (lihat bab Docker) |

Catatan 9Router: dashboard memakai kata sandi bawaan dari pembuatnya. 9Router menolak login jarak jauh sampai kata sandi itu diganti, jadi ganti terlebih dulu dari mesin itu sendiri di `http://127.0.0.1:20128` (dari komputer lain: `ssh -L 20128:127.0.0.1:20128 <mesin>`, lalu buka `http://localhost:20128`). Data akun disimpan di `~/.9router` dan hanya ikut backup bila Anda memasang kunci `age` (lihat bab Backup).

### Apache untuk situs yang butuh .htaccess
Pasang **Apache** dari tab Web server, lalu nyalakan. Apache hanya mendengarkan di `127.0.0.1:8080` dan tidak bisa dijangkau dari jaringan; nginx tetap memegang HTTPS dan pembatasan jaringan privat. Setelah menyala, centang **Layani dengan Apache** saat menambah situs PHP atau statis (**Website > Tambah situs**). Situs itu muncul dengan jenis Apache dan tab filternya sendiri.

Batas: situs Apache memakai satu vhost per situs (`.htaccess` berlaku, daftar isi folder dimatikan). Pengaturan lanjutan per situs (aturan rewrite, alias) dari panel belum tersedia untuk jenis ini, dan WordPress tetap dilayani nginx. Perintah di Terminal: `macpanel app install httpd`, `macpanel service start httpd`, `macpanel site add <nama> <folder> --apache`.

## Cloudflare Tunnel (opsional)
`cloudflared` dipasang dari Homebrew lewat halaman Aplikasi. Setelah dipasang belum ada yang terbuka: akses publik dinyalakan per situs di tab **Publik**, dengan alamat sementara atau alamat tetap di domain Anda sendiri (lihat bab Website). Status "Berjalan" berarti ada tunnel aktif. **Hentikan** menutup semua akses publik sekaligus, termasuk alamat tetap dan webhook GitHub, jadi sesudahnya tiap situs perlu dibuka lagi. Menghapus aplikasi juga menutup semuanya.

## MacPanel di menu bar
Ikon kecil di kanan atas layar Mac, tanpa membuka browser. Ikonnya hanya muncul di Mac tempat MacPanel terpasang, bukan di ponsel atau komputer lain yang membuka panel.

Pemasangan baru sudah membawanya, kecuali dengan `./install.sh --no-menubar`. Bila MacPanel sudah terpasang sebelumnya, halaman Ringkasan menawarkannya satu kali. Sesudah itu tombol **Pasang** dan **Hapus** ada di bagian bawah halaman **Aplikasi**, untuk admin. Aplikasinya ada di `~/Applications/MacPanel.app` dan ikut diperbarui bersama MacPanel.

| Di samping ikon | Artinya |
|---|---|
| Tanpa tanda | Semua berjalan normal |
| Angka | Jumlah hal yang perlu diperhatikan |
| `?` | Keadaannya belum diketahui |
| `!` | MacPanel tidak menjawab |

- **Isi menu**: peringatan, daftar situs dan statusnya, pembaruan MacPanel, memori, disk, dan backup terakhir. Klik sebuah baris untuk membuka halamannya di panel, atau situsnya.
- **Yang tidak bisa**: menyalakan atau mematikan layanan dan situs. Untuk itu buka panelnya.
- **Jalankan ulang MacPanel** hanya tampil bila panel tidak menjawab pada beberapa pemeriksaan berturut-turut. Situs dan database tidak ikut dimulai ulang.
- **Pemberitahuan di Mac ini** mati sampai Anda menyalakannya; saat itu macOS meminta izin. Anda mendapat satu pesan saat masalah muncul dan satu saat pulih. Bila izinnya pernah ditolak, nyalakan di System Settings > Notifications > MacPanel.
- **Pemberitahuan tidak muncul di layar** selama layar Mac dibagikan atau dilihat dari jauh, misalnya lewat Screen Sharing. Itu bawaan macOS. Pesannya tetap ada di Notification Center: klik jam di kanan atas layar. Untuk mengubahnya, buka System Settings > Notifications dan izinkan pemberitahuan saat layar dicerminkan atau dibagikan (*when mirroring or sharing the display*). Orang yang melihat layar Anda lalu ikut melihat pesannya.
- **Buka saat login** bisa dimatikan di menunya. Untuk membukanya sendiri, buka MacPanel dari folder Applications di folder rumah Anda.
- **Bahasa** mengikuti macOS, atau pilih Indonesia atau English.

Dari Terminal: `macpanel app install menubar` dan `macpanel app remove menubar`. Menghapus mengeluarkan aplikasi, jadwal buka saat login, dan pengaturannya.

Bila MacPanel dirakit dari kode sumber, aplikasi ini ikut dirakit di Mac Anda dengan Command Line Tools. Bila gagal, panelnya tetap berjalan dan pesannya menyebut sebabnya.

## Menghapus aplikasi opsional
Hapus memerlukan verifikasi ulang dan mengetik nama aplikasi. Data pengguna aplikasi tidak dihapus. Menghapus Docker juga menyisakan container, image, dan volumenya, dan dipakai lagi bila Docker dipasang ulang; foldernya disebut di hasil penghapusan.

## Unduhan besar yang sering terputus

Bila jaringan sering memutus unduhan besar (tanda: instalasi npm/pnpm gagal dengan `ECONNRESET`, misalnya saat memasang proyek Next.js), nyalakan proxy lokal yang melanjutkan unduhan dari titik putus:

```
macpanel proxy enable     # nyalakan (LaunchAgent, hanya 127.0.0.1:4873)
macpanel proxy status     # keadaan dan isi cache
macpanel proxy disable    # matikan; cache dipertahankan
macpanel proxy purge      # hapus cache
```

- Hanya dipakai oleh instalasi proyek dari panel/`macpanel` (Next.js dan sejenisnya) saat proxy aktif dan sehat; bila proxy mati, instalasi langsung ke registry seperti biasa.
- Bukan proxy umum: hanya GET, hanya alamat paket npm, hanya ke registry npm resmi. Berkas diperiksa terhadap integritas SHA-512 dari registry sebelum dianggap lengkap.
- Unduhan yang terputus tetap berlanjut di latar; percobaan berikutnya langsung memakai hasilnya. Cache disimpan di `~/.cache/macpanel/regproxy` (berkas lama dipangkas otomatis).
- Proyek di luar `macpanel` (menjalankan `npm install` sendiri) memakainya dengan `npm_config_registry=http://127.0.0.1:4873/`.

## Domain `.lab`
dnsmasq menjawab semua `*.lab` dengan alamat jaringan privat Mac ini, dan nginx menyajikan HTTPS memakai sertifikat lokal (mkcert). Perangkat klien perlu memercayai CA lokal tersebut dan memakai Mac ini sebagai DNS untuk domain `.lab` (di Tailscale: Split DNS). Langkah untuk iPhone dan iPad ada di bab Website; pemeriksaan DNS ada di **Sistem > DNS**.

# Pemantauan dan sistem

## Ringkasan dan Pantau
Panel mencatat satu sampel tiap 30 detik dan menyimpannya 7 hari. Grafik hanya berisi pengukuran nyata; bila satu nilai gagal dibaca, titiknya kosong (bukan 0). Judul Ringkasan menjawab apakah server sehat. Bila ada masalah penting (layanan atau situs mati, disk hampir penuh), judulnya menyebut jumlahnya, dan **Lihat** membuka lonceng Peringatan. Peringatan yang lebih kecil hanya ada di lonceng.

- **CPU**: pemakaian total, beban rata-rata 1, 5, dan 15 menit dengan keadaan (Ringan bila di bawah separuh jumlah inti, Sibuk, atau Penuh bila melebihi jumlah inti), dan tiga proses tersibuk saat ini. Persen proses dihitung per satu inti seperti Activity Monitor, jadi bisa lebih dari 100%.
- **Memori**: App Memory + Wired + Compressed, sama dengan definisi Activity Monitor macOS (memori yang dipakai cache tidak dihitung terpakai). Di bawah persen ada bilah rincian: Aplikasi, Wired (sistem), Dikompresi, dan Cache berkas (diarsir, bisa dilepas kapan saja), plus Swap dan Tekanan memori (Normal, Mulai berat, Kritis), serta tiga proses yang paling banyak memakai memori (RSS: memori fisik yang sedang dipegang proses; angkanya bisa sedikit berbeda dari kolom Memori di Activity Monitor, dan aplikasi seperti Chrome tampil per proses, bukan digabung). Swap "Belum dipakai" berarti macOS belum membuat berkas swap sama sekali; itu kondisi sehat. Nilai yang gagal dibaca tidak ditampilkan, bukan ditulis 0.
- **Disk**: volume data. Ukuran memakai basis 1000 (GB) seperti Pengaturan Sistem macOS; memori memakai basis 1024 seperti Tentang Mac Ini. Kartu juga menampilkan ruang "dapat dibersihkan" yang bisa dibebaskan macOS sendiri; Pengaturan Sistem menjumlahkannya ke angka "tersedia", sedangkan angka "bebas" di panel adalah ruang yang benar-benar kosong.
- **Beban**: load average.
- **Bandwidth**: selisih byte per antarmuka jaringan; total periode adalah jumlah selisih, sehingga angkanya tidak turun setelah Mac dimulai ulang. Kartu Jaringan di Ringkasan juga menampilkan total masuk dan keluar satu jam terakhir, puncak laju masuk, dan grafik laju masuk; angkanya hanya dari kartu jaringan fisik, karena lalu lintas Tailscale ikut lewat sana dan akan terhitung dua kali.

## Perangkat keras
Kartu **Kesehatan mesin** di Ringkasan dan bagian **Perangkat keras** di Pantau menampilkan suhu CPU, GPU, dan SSD, kecepatan kipas, daya sistem, tekanan memori, kesehatan SSD, dan perkiraan disk penuh. Satu sampel tiap 30 detik, disimpan 7 hari.

- **Sumber.** `macmon` (Apple Silicon, tanpa sudo) adalah sumber utama untuk suhu CPU/GPU, kipas, daya, dan tekanan memori. Suhu SSD dibaca dari SMART lewat `smartmontools` (tanpa sudo). Suhu memori dan suasana hanya ada bila Netdata terpasang. Bila macmon tidak ada, suhu diambil dari Netdata dan layar memberi catatan bahwa skalanya berbeda. Tanpa keduanya, layar menyebut "tidak ada sumber suhu" dan tidak menampilkan angka. Pasang macmon dengan `brew install macmon`.
- **Daya** hanya dibaca dari macmon: daya sistem, lalu CPU, GPU, Neural Engine, dan RAM dari sensor chip. **Lainnya** adalah sisa daya sistem yang tidak punya sensor sendiri (SSD, disk USB, Wi-Fi, kipas, rugi catu daya). Saat mesin santai, Lainnya memang bagian terbesar. Riwayat per komponen terkumpul sejak MacPanel 0.2.0 dipasang.
- **Nilai yang mustahil** (suhu di luar 5 sampai 125 derajat, kipas negatif, dan sejenisnya) dibuang, bukan diganti angka lain.
- **Tekanan memori** lebih berarti daripada persen memori terpakai: tekanan tinggi berarti macOS terpaksa memampatkan atau menukar isi memori ke disk.
- **Kesehatan SSD** hanya status SMART (Sehat atau Bermasalah). Persen keausan tidak tersedia tanpa sudo, jadi tidak ditampilkan.
- **Perkiraan disk penuh** memakai tren linear dan baru muncul setelah ada data minimal 24 jam. Bila pemakaian naik-turun tidak beraturan, perkiraan diberi catatan "kasar" dan tidak memicu peringatan.
- **Data basi.** Bila sampel terakhir lebih dari 2 menit, layar menandainya basi dan tidak menampilkan angka lama sebagai kondisi sekarang.

### Beban, aktivitas disk, dan sensor tambahan

- **Beban inti CPU dan GPU.** Grafik ini memisahkan inti kencang, inti hemat, dan GPU, jadi terlihat bagian mana yang membuat mesin panas (misalnya GPU saat game).
- **Aktivitas disk.** Laju baca dan tulis gabungan semua disk, internal dan tambahan. Angkanya diukur sesaat tiap 30 detik, jadi lonjakan singkat di antaranya bisa terlewat.
- **Suhu memori dan udara dalam casing** ikut digambar di grafik suhu bila sensornya memberi data. Udara dalam casing diukur di dalam mesin, bukan suhu ruangan.

### Disk tambahan

Kartu **Disk tambahan** di Pantau mencantumkan setiap disk tambahan yang terbaca sistem (USB, Thunderbolt, jaringan), tanpa nama yang ditulis tetap.

- **Riwayat.** Pemakaian tiap disk dicatat tiap 5 menit dan disimpan 7 hari. Di bawah batang pemakaian ada garis kecil berskala 0 sampai 100% dan keterangan naik atau turun dalam rentang yang dipilih. Disk yang baru dicolok langsung tampil; riwayatnya menyusul setelah dua catatan.
- **Disk yang dicabut** tetap terlihat dengan tanda "Tidak terpasang" dan waktu terakhir terlihat, sampai riwayatnya habis.
- **Peringatan.** Disk tambahan diperingatkan saat terisi 90% (penting pada 95%). Disk yang menghilang diperingatkan selama 1 jam lalu hilang sendiri, karena panel tidak bisa membedakan disk yang sengaja dicabut dari disk yang putus. Status SMART "rusak" pada disk mana pun menjadi peringatan penting.
- **Suhu dan kesehatan disk USB.** Kebanyakan disk USB tidak meneruskan SMART ke macOS, jadi suhu dan kesehatannya tidak bisa dibaca. Panel menuliskannya apa adanya ("tidak dilaporkan disk ini") dan tidak menebak.

## Analitik
Menu **Analitik** menampilkan kunjungan ke semua situs sekaligus; tab **Trafik** di tiap situs menampilkan hal yang sama untuk satu situs. Rentangnya hari ini, 7 hari, 30 hari, 3 bulan, atau 1 tahun. Semuanya dihitung dari log nginx di Mac ini: tidak ada skrip yang dipasang di situs Anda dan tidak ada yang dikirim ke layanan luar.

- **Halaman dibuka** adalah halaman yang benar-benar tampil. **Permintaan lain** adalah gambar, skrip, data aplikasi, dan bot.
- **Pengunjung** dihitung dari IP yang berbeda. Beberapa orang di satu jaringan bisa terhitung satu, dan satu orang yang berganti jaringan bisa terhitung dua.
- **Negara** hanya diketahui untuk pengunjung lewat akses publik, karena Cloudflare yang menyebutkannya.
- **Browser, sistem, perangkat, dan bot** dibaca dari nama yang dikirim browsernya, yang bisa dipalsukan.
- **Perbandingan** dengan periode sebelumnya memakai jam yang sama, dan hanya muncul bila periode itu memang tercatat.
- Semua situs tercatat, juga yang aturan WAF-nya **Mati**. Situs yang dijeda dan MacPanel sendiri tidak.

### Masa simpan dan hapus log
Kartu **Penyimpanan log kunjungan** di bagian bawah halaman Analitik mengatur berapa lama catatan disimpan:

| Catatan | Bawaan | Pilihan |
|---|---|---|
| Alamat IP, halaman, kejadian WAF, dan riwayat penjagaan | 30 hari | 7, 30, 90, atau 365 hari |
| Log akses nginx, yang memuat alamat lengkap setiap permintaan | 7 hari | 7, 14, atau 30 hari |
| Temuan di isi formulir: IP, halaman, dan nama kolom, tanpa isinya | ikut log akses nginx | ikut log akses nginx |
| Angka tanpa IP dan halaman, untuk grafik jangka panjang | 13 bulan | tetap |

Memperpendek masa simpan langsung menghapus yang lebih lama. **Hapus log** menghapus catatan satu situs atau semua situs: statistik, kejadian dan riwayat WAF, temuan di isi formulirnya, dan baris log nginx-nya, termasuk salinan yang sudah dirotasi. Penghapusan tidak bisa dibatalkan, hanya untuk admin, dan tercatat di Aktivitas. Pengaturan WAF dan daftar blokir tidak ikut terhapus. Salinan di backup lama tidak ikut terhapus.

## Konektivitas
Bagian **Konektivitas** di Pantau (dan dua baris di kartu Kesehatan mesin) mengukur satu kali per menit, disimpan 7 hari:

- **Tailscale**: status (Tersambung, Berhenti, Perlu login), apakah Mac ini online di Tailscale, dan jumlah perangkat lain yang online. Berhenti atau tidak online berarti akses jarak jauh ke Mac ini terputus.
- **Internet**: waktu bolak-balik satu permintaan HTTPS kecil ke dua server publik (`1.1.1.1` dan `8.8.8.8`). Internet dianggap terputus hanya bila keduanya gagal.
- **DNS**: apakah nama lokal (domain panel) dan satu nama publik dijawab.
- Persen ketersediaan dihitung dari sampel yang ada, bukan dari waktu: bila panel sendiri mati, itu tidak dihitung sebagai internet turun. Pengukuran yang gagal dijalankan tidak pernah ditulis sebagai "mati".

## Lonceng Peringatan

Lonceng **Peringatan** di bilah atas berisi masalah yang sedang terjadi; tiap peringatan hilang sendiri saat masalahnya selesai.

- **Tandai dibaca** menyingkirkan peringatan dari daftar dan dari Ringkasan, untuk akun Anda saja. Peringatannya pindah ke bagian **Sudah dibaca** di bawah daftar sampai masalahnya selesai, dan tampil sebagai baru lagi bila memburuk atau terulang sesudah 10 menit.
- Masalah penting yang sudah dibaca tetap disebut dalam satu baris di Ringkasan sampai selesai. Layanan yang mati juga tetap dihitung di judulnya.
- **Riwayat** mencatat kapan peringatan muncul dan selesai selama 30 hari. Yang masih aktif bisa diklik untuk membuka halamannya. Admin bisa **Kosongkan riwayat**; yang masih aktif tidak ikut terhapus.
- Berapa sering satu situs mati, sampai 90 hari ke belakang, ada di kartu **Ketersediaan** di halaman situs itu (lihat bab Website).
- Menutup disk image dan melepas disk dari panel tidak memicu peringatan.

### Yang memicu peringatan

| Kelompok | Peringatan muncul saat |
|---|---|
| Disk | Disk internal terisi 85% (penting pada 92%), disk tambahan 90% (penting pada 95%), disk internal diperkirakan penuh dalam 14 hari (penting: 3 hari), status SMART bermasalah, atau disk tambahan menghilang |
| Memori | Memori terpakai 95%, tekanan memori 80% (penting pada 90%), swap di atas 2 GB, atau swap di atas 1 GB yang tertinggal walau RAM bebas lebih dari 50% selama 30 menit |
| Suhu | CPU atau GPU 85 °C (penting pada 95 °C), SSD 70 °C (penting pada 80 °C), atau macOS membatasi kecepatan CPU |
| Layanan dan situs | Layanan mati, situs tidak menjawab atau menjawab error, situs menunggu Docker, atau sertifikat habis dalam kurang dari 14 hari |
| Salinan uji | Salinan gagal diperbarui atau pekerjaannya berhenti di tengah jalan, atau 14 hari tidak dibuka dan tidak menerima push |
| Worker dan cron | Jalan terakhir sebuah cron gagal (untuk cron yang berjalan lebih dari sekali per jam: gagal dua kali berturut-turut), worker terus berhenti (terlihat di tiga dari enam menit terakhir), atau macOS tidak memuatnya. Yang dijeda tidak diperiksa |
| Backup | Belum ada backup, backup terakhir sudah lama, backup terjadwal terlambat, backup terakhir hanya sebagian (ada database yang tidak ikut), disk backup tidak terpasang padahal backup berikutnya tinggal sehari lagi atau sudah terlewat, salinan offsite bermasalah, atau backup tidak lolos uji pulih (penting) |
| Repo git | Ada commit yang lebih dari 7 hari hanya ada di Mac ini |
| Konektivitas | Tailscale berhenti atau tidak online selama 2 menit (penting), internet terputus 3 menit, internet lambat (rata-rata di atas 300 ms), atau nama `.lab` tidak terjawab 2 menit |
| Login | Lima percobaan gagal dalam 15 menit, login yang diblokir (penting), atau login dari perangkat baru |
| Jaringan rumah | Layanan terbuka ke jaringan rumah; lihat "Paparan layanan ke jaringan rumah" di bawah |
| Proxy | Penjaga mematikan proxy, mode ketat menahan lalu lintas, atau cakupan Semua aplikasi berhenti |
| Akses publik | Situs yang terbuka tanpa batas waktu mendapat alamat baru; tampil selama sehari |
| Isolasi | Situs terisolasi tidak berjalan (penting), atau masa percobaannya selesai |
| WAF | Ada alamat yang diblokir otomatis dalam 24 jam terakhir, 20 alamat atau lebih diblokir dalam 10 menit (penting), blokir otomatis tidak bisa dipasang lebih dari 10 menit, pemeriksa isi formulir berhenti dan tidak bisa dinyalakan lagi (penting bila ada situs yang memakai Blokir), mode darurat menyala, **Sedang diserang** menyala lebih dari 24 jam tanpa batas waktu, halaman pemeriksanya tidak jalan (penting), atau **Daftar alamat jahat** tidak bisa diperbarui lebih dari 2 hari |
| MacPanel | Ada versi baru MacPanel |
| Pembaruan otomatis | Satu alat gagal diperbarui, atau jalan terakhir tidak selesai |
| Celah paket | Paket proyek yang ikut ke server punya celah kritis |
| Masa dukungan | Versi PHP, runtime, atau database yang dipakai tidak lagi mendapat perbaikan keamanan, atau tinggal 30 hari |

Batas suhu, tekanan memori, dan swap bisa diubah; lihat "Mengatur ambang peringatan" di bawah.

Bila panel gagal membaca sesuatu, peringatan yang terakhir diketahui dipertahankan, bukan dianggap pulih. "Status layanan tidak terbaca" muncul setelah 2 menit dan "Daftar disk tidak terbaca" setelah 15 menit. Yang kedua biasanya berarti satu disk eksternal macet; periksa disk itu. Pemantauan yang berhenti (perangkat keras, konektivitas, paparan layanan) juga diberitahukan.

## Notifikasi ponsel
Di **Pengaturan > Notifikasi**, kartu **Notifikasi ponsel**, peringatan penting dapat dikirim ke ponsel lewat [ntfy](https://ntfy.sh) (aplikasi gratis untuk Android dan iOS), termasuk pesan "pulih" saat masalah selesai.

1. Klik **Buat topik acak**, lalu **Simpan**. Salin topik yang tampil (hanya tampil sekali) dan berlangganan topik itu di aplikasi ntfy di ponsel.
2. Klik **Kirim pesan uji** untuk memastikan sampai di ponsel, lalu **Aktifkan**.
3. Pilih tingkat: hanya yang penting, atau penting dan perhatian.
4. Pilih **Bahasa pesan**: Bahasa Indonesia atau English. Boleh berbeda dari bahasa panel.

Yang perlu diketahui:
- **Topik berfungsi seperti kata sandi.** Di ntfy.sh publik, siapa pun yang tahu topik dapat membaca pesannya. Panel menyimpannya terenkripsi dan tidak pernah menampilkannya lagi, mencatatnya di audit, atau mengirimnya lewat API.
- **Pesan melewati server ntfy** yang dipilih. Isinya hanya judul dan detail peringatan, tanpa kata sandi atau jalur berkas. Untuk kendali penuh, jalankan ntfy sendiri dan isi alamatnya (harus https, bukan alamat internal).
- **Penyalaan pertama diam**: peringatan yang sudah ada saat notifikasi pertama kali diaktifkan tidak dikirim, hanya yang baru. Pesan uji menjawab "apakah jalurnya berfungsi".
- **Tidak berisik**: sebuah peringatan harus terlihat dua menit berturut-turut sebelum dikirim, tidak dikirim ulang selama masih aktif (kecuali yang penting, diingatkan tiap 6 jam), dan paling banyak 12 pesan per jam.
- **Blokir otomatis** dikirim segera untuk yang pertama, sesudah itu paling banyak satu ringkasan per jam. Pesannya tidak memuat alamat IP atau halaman.
- Hanya admin lewat sesi manusia dengan verifikasi kata sandi ulang yang dapat mengubahnya. Token API tidak pernah boleh.

### Telegram
Kartu **Telegram** di Pengaturan mengirim peringatan yang sama lewat bot Telegram milik Anda, ke chat pribadi atau grup tim. Bisa dipakai bersama ntfy atau menggantikannya.

1. Di Telegram, buka **@BotFather**, kirim `/newbot`, lalu tempel token yang diberikan di kartu Telegram.
2. Buka bot itu dan tekan **Start**, atau masukkan bot ke grup tim.
3. Klik **Cari chat**, pilih tujuannya, kirim pesan uji, lalu **Aktifkan**.

Token disimpan terenkripsi dan tidak ditampilkan lagi. Tingkat dan bahasa pesan mengikuti kartu Notifikasi ponsel. Pakai bot khusus untuk panel: bot yang sudah dipakai program lain tidak bisa mencari chat.

### Ringkasan mingguan
Kartu **Ringkasan mingguan** di Pengaturan mengirim satu pesan tiap minggu lewat ntfy dan Telegram yang sudah aktif: jumlah peringatan, umur backup dan hasil uji pulih, situs yang sempat bermasalah, jumlah gangguan situs dan yang terlama (hanya bila ada), sisa disk, pembaruan yang menunggu, paket dengan celah kritis, versi yang habis dukungan, situs yang terbuka ke internet tanpa batas waktu, dan repo dengan commit yang lama belum terkirim. Pesannya datang juga saat semuanya baik, jadi pesan yang tidak datang adalah tanda untuk memeriksa Mac.

- Bawaannya mati. Pilih hari dan jamnya, lalu nyalakan.
- **Lihat contoh** menampilkan isi pesan saat ini tanpa mengirimnya. **Kirim sekarang** mengirimnya di luar jadwal.
- Bila Mac mati pada jam itu, ringkasan dikirim sekali setelah Mac menyala lagi.
- Yang tidak bisa dibaca panel tidak disebutkan. Isinya hanya angka dan nama situs, folder, atau disk, tanpa jalur berkas dan kata sandi.

## Mengatur ambang peringatan

Di **Pengaturan > Notifikasi** ada kartu "Ambang peringatan suhu dan memori". Isinya batas "perhatian" dan "penting" untuk suhu CPU/GPU, suhu SSD, tekanan memori, serta batas swap. Angka bawaan hanyalah tebakan beralasan, jadi sebaiknya disesuaikan setelah Anda melihat grafik di Pantau beberapa hari: pasang batas sedikit di atas puncak normal mesin Anda supaya peringatan yang muncul berarti.

- Perubahan langsung dipakai lonceng di bilah atas dan notifikasi ponsel, tanpa memulai ulang panel.
- Batas "perhatian" harus lebih rendah dari batas "penting". Angka di luar rentang masuk akal (misalnya suhu di bawah 40 °C yang akan membuat peringatan menyala terus) ditolak dengan pesan yang jelas.
- Koma desimal boleh dipakai (72,5).
- Tombol "Kembalikan ke bawaan" mengembalikan semuanya.
- Hanya admin yang dapat mengubah. Akun hanya-baca dan token API hanya dapat melihat. Setiap perubahan tercatat di Aktivitas.

## Paparan layanan ke jaringan rumah

Kartu **Terbuka ke jaringan rumah** di **Sistem > Firewall & port** (ringkasannya juga ada di Pantau) menjawab satu pertanyaan: adakah layanan di Mac ini yang bisa dijangkau perangkat lain di jaringan rumah padahal seharusnya hanya lokal? Layanan pengembangan (database, cache, penangkap email) sebaiknya hanya mendengar di `127.0.0.1`; akses jarak jauh lewat Tailscale.

- Setiap 5 menit panel mendaftar layanan yang mendengar di luar loopback, lalu mencoba menyambung ke alamat jaringan rumah Mac ini, dari Mac ini sendiri. Layanan dianggap terbuka bila sambungan itu berhasil dan tidak ada aturan yang memblokirnya. Ini bukan bukti bahwa perangkat lain bisa masuk; bukti akhirnya adalah mencoba dari perangkat lain di Wi-Fi yang sama. Port yang aturan blokirnya sedang berlaku ditampilkan sebagai "Diblokir".
- Peringatan muncul bila layanan yang sama terlihat terbuka 2 kali berturut-turut (sekitar 10 menit), supaya layanan yang baru naik tidak langsung memicu alarm. Peringatan ikut dikirim ke notifikasi ponsel bila itu dinyalakan. Port yang menyimpan data (database, Redis, Memcached) dinilai "penting", yang lain "perhatian".
- Layanan bawaan macOS (AirPlay, Continuity, dan sejenisnya) ditandai "Bagian macOS" dan tidak memicu peringatan.
- **SSH (port 22)** ikut tercantum. Tidak ada aturan yang memblokirnya dari jaringan rumah, dan itu disengaja; yang menjaga adalah login dengan kunci. Kartu **Login SSH** di tab yang sama menunjukkan apakah kata sandi, root, dan kode interaktif ditolak.
- **Yang ditandai wajar**: layanan yang memang sengaja terbuka (misalnya nginx, yang menjawab tetapi menolak perangkat di luar Tailscale Anda) dicatat menurut nama proses dan portnya. Tombol **Tandai wajar** menambahkan, **Cabut tanda** menghapus. Ini hanya mengubah peringatan, tidak menutup port; untuk menutup, tekan **Blokir** di barisnya atau ikat layanannya ke 127.0.0.1. Hanya admin yang dapat mengubah, dan setiap perubahan tercatat di Aktivitas.
- **Batas yang perlu diketahui**: nama proses hanya terlihat untuk layanan milik pengguna ini. Layanan milik sistem (misalnya SSH dan Screen Sharing) ditemukan dari sambungan ke port 1 sampai 1024 serta beberapa port penting, dan namanya ditebak dari nomor port. Port di atas 1024 milik sistem tidak ditemukan. Pemeriksaan ini mengirim sambungan singkat ke port-port itu setiap 5 menit, yang dapat tercatat di log layanan terkait.
- Dari Terminal: `macpanel sys exposure` menampilkan hasil mentah (JSON).
- **Memblokir port dari jaringan rumah**: tekan **Blokir** di baris layanannya, lalu setujui. Barisnya berubah menjadi "Diblokir" setelah aturannya berlaku. Untuk port lain, atau untuk memblokir perangkat Tailscale juga, pakai **Tambah aturan** di kartu **Port yang diblokir**. **Hapus aturan** membukanya lagi.
- **Helper firewall**: panel tidak memegang hak root, jadi ia memakai helper kecil yang dipasang sekali. Pasang dari kartu itu dengan kata sandi login Mac (dipakai sekali, tidak disimpan atau dicatat) atau lewat `macpanel firewall install` di Terminal. Selama helper belum terpasang atau firewall paket (pf) mati, tombol **Blokir** tidak aktif dan sebabnya tertulis di bawah tabel. **Hapus helper dan semua aturan** melepasnya tanpa kata sandi Mac.
- **Status aturan**: "Berlaku" berarti helper membaca aturan itu dari firewall yang sedang berjalan; "Tidak berlaku" berarti aturannya tertulis tetapi portnya terbuka (jalankan `macpanel firewall install` untuk memasangnya lagi); "Belum terbukti" berarti helper tidak menjawab. Bukti akhir tetap uji dari perangkat lain di Wi-Fi yang sama.

## Halaman Sistem
| Tab | Isi |
|---|---|
| Firewall & port | Layanan yang terbuka ke jaringan rumah, port yang diblokir, dan siapa yang bisa login lewat SSH |
| Proses | Semua proses milik Anda, urut CPU atau memori, dengan pencarian; proses pengembangan dapat dihentikan |
| Ruang disk | Sisa ruang, pemakaian per folder, dan pembersihan |
| Memori | Cukup atau tidak, pemakai terbesar, layanan yang bisa dihentikan, dan swap |
| Paket | Semua paket Homebrew (formula dan aplikasi Mac): versi, pembaruan, dipakai oleh; hapus alat yang tidak dipakai lagi |
| DNS | Apakah situs `.lab` dikenali di Mac ini dan di perangkat Tailscale, beserta langkah perbaikannya (hanya baca), lalu DNS terenkripsi untuk situs internet |
| Tailscale | Bisa dijangkau dari luar rumah atau tidak, perangkat yang tersambung, dan perintah Terminal bila bermasalah |
| Proxy | Jalur keluar internet lewat proxy (lihat bab Proxy) |

Docker ada di halamannya sendiri, dan cara menghapus MacPanel ada di **Pengaturan > Tentang**.

Perubahan firewall dilakukan lewat helper yang dipasang sekali (lihat di atas). Mengubah menu Berbagi macOS butuh `sudo` dan tidak dilakukan dari halaman ini; panel hanya menampilkan perintahnya.

Alamat halaman mengikuti tab yang dibuka (misalnya `#/sistem/dns`), jadi muat ulang, tombol Kembali, dan tautan ke satu tab bekerja.

### Tab DNS
Kartu pertama, **Alamat .lab**, memeriksa dua jalur secara terpisah, karena keduanya bisa rusak sendiri-sendiri:

- **Di Mac ini**: nama `.lab` dijawab resolver lokal (port 5354) dengan `127.0.0.1`, jadi tetap jalan tanpa internet atau Tailscale. Tanpa resolver lokal, yang diperiksa adalah server yang memang dipakai macOS.
- **Di perangkat Tailscale**: ponsel dan laptop mendapat alamat Tailscale Mac ini dari dnsmasq. Yang diperiksa adalah jawaban dnsmasq dan pengaturan split DNS Tailscale. Tanpa Tailscale barisnya bertuliskan "Tidak terpasang"; itu bukan kerusakan.

Situs diringkas menjadi satu baris dan baru didaftar bila ada yang salah alamat. Bila satu jalur rusak, sebabnya disebut dan langkah perbaikannya tampil berurutan dengan tombol **Salin**; Anda menjalankannya di Terminal. Yang bisa dikerjakan panel menunjuk ke kartu **Berkas dnsmasq** di bawahnya. Isi berkas resolver dan dnsmasq ada di **Cara kerja dan batasnya**. Panel memeriksa dari Mac ini, jadi tidak bisa memastikan DNS Tailscale menyala di ponsel Anda. Dari Terminal: `macpanel sys dns`.

Kartu kedua, **Berkas dnsmasq**, menentukan siapa yang bisa mengubah dnsmasq, program yang menjawab nama `.lab`. Ia berjalan sebagai root, sedangkan folder Homebrew tempat asalnya bisa diubah program apa pun di akun Anda.

- **Kunci berkasnya** memindahkan salinan program dan konfigurasinya ke `/Library/MacPanelDNS`, folder milik root. Kartu menampilkan dulu nama dan alamat yang akan dijawab, lalu meminta kata sandi login Mac satu kali. Nama `.lab`, dan nama internet bila DNS terenkripsi menyala, tidak terjawab beberapa detik. Sesudah itu jawabannya diuji, dan bila ada yang tidak terjawab semuanya dikembalikan seperti semula.
- **Perlu diperbarui** muncul bila dnsmasq yang terkunci tidak menjawab, bila alamat Tailscale Mac ini berubah, bila Homebrew memasang dnsmasq yang lebih baru, atau bila rilis panel membawa skrip baru. Selama alamat Tailscale-nya belum diperbarui, perangkat lain tidak bisa membuka situs `.lab`, dan sesudah Mac dimulai ulang dnsmasq tidak bisa menyala.
- **Ubah siapa yang dijawab** membuka atau menutup dnsmasq untuk perangkat Tailscale Anda.
- **Kembali ke cara Homebrew** memakai lagi layanan dan berkas Homebrew.

Konfigurasi yang memuat pilihan yang tidak dikenal MacPanel tidak dikunci: barisnya disebut, dan tidak ada yang diubah. Perintahnya ada di bagian `macpanel dns` di bab Perintah macpanel.

Kartu ketiga, **DNS terenkripsi**, menyangkut nama situs di internet, bukan `.lab`: menyalakan atau mematikannya, memilih penyedia, melihat keadaannya, dan menguji apakah DNS Anda dicegat. Cara kerjanya ada di bagian DNS terenkripsi di bab Proxy.

### Tab Proses
Daftar bisa diurutkan menurut **CPU** atau **Memori**, dicari (nama, PID, folder, port), dan disaring ke **Bisa dihentikan**. Proses pengembangan menampilkan nama folder proyek dan port yang dibukanya, supaya beberapa `node` atau `python` bisa dibedakan. Hanya nama foldernya yang tampil, tanpa jalur lengkap dan tanpa argumen perintah.

Tombol **Hentikan** (SIGTERM, dengan mengetik ulang nama proses) hanya ada pada proses pengembangan milik Anda seperti node, php, dan python. Proses yang dijaga launchd, turunan layanan panel atau Homebrew, dan program di dalam paket aplikasi lain tidak bisa dihentikan dari sini; semua syarat itu diperiksa ulang tepat sebelum sinyal dikirim. Dari Terminal: `macpanel sys procs` (40 teratas) atau `macpanel sys procs --all`.

### Tab Ruang disk
Di atas tab ini ada pilihan *Semua disk*, *Internal*, dan tiap disk eksternal yang sedang terpasang:

- **Semua disk**: pemakaian tiap disk (internal, eksternal, jaringan), jenis SSD atau HDD, dan status hampir penuh. **Lihat isi**, atau **Lihat isi dan bersihkan** untuk disk internal, membuka disk itu. Disk yang pernah dianalisis tetapi sedang tidak terpasang disebut namanya. Volume sistem macOS disembunyikan. Dari Terminal: `macpanel sys volumes`.
- **Internal**: pemakaian folder di Mac dan pembersihan. Klik nama folder untuk melihat isinya: ukuran tiap bagian, kapan terakhir berubah, dan untuk aplikasi kapan terakhir dibuka. **Lihat folder rumah** mulai dari `~`. Halaman ini hanya menghitung, tidak menghapus, dan hanya untuk admin. Tanda `≥` berarti macOS menolak sebagian isinya atau waktunya habis. Dari Terminal: `macpanel sys folder <folder>`.
- **Disk eksternal**: tab **Folder** (pemakaian tiap folder di akar disk dan porsinya dari total terpakai) dan tab **File besar** (200 MB ke atas, bisa dicari, jalurnya bisa disalin). Isi disk dianalisis di latar lewat **Analisis sekarang** (paling lama 3 menit) dan hasilnya disimpan. Panel hanya membaca; bila waktunya habis, hasilnya ditandai belum lengkap. Disk jaringan dan disk image tidak ditelusuri. Dari Terminal: `macpanel sys vol scan /Volumes/<nama>` dan `macpanel sys vol last`.

#### Membersihkan disk internal
**Analisis ulang** memindai semuanya sekaligus.

- *Bisa dibersihkan* berisi cache yang aman, dengan satu tombol **Tinjau pembersihan**, lalu installer lama dan dependensi proyek. Jumlah di atasnya tidak memuat cache yang aplikasinya masih berjalan.
- *Perlu Anda putuskan* berisi cache besar dan backup sekali pakai, aplikasi, dan file besar.
- *Perawatan dan riwayat* berisi sisanya.

#### Memasang, melepas, dan mengeluarkan disk
- **Pasang**: disk eksternal yang tercolok tetapi volumenya tidak terpasang tampil di bawah *Tercolok, belum terpasang* dengan status **Tidak terpasang**. Tombol **Pasang** memasangnya lagi (`diskutil mount`, tanpa sudo). Untuk disk APFS yang dipasang adalah volume di kontainernya, bukan partisi fisiknya. Partisi EFI, Microsoft Reserved, recovery, dan volume sistem tidak ditampilkan. Volume terenkripsi yang terkunci dibuka lewat Finder atau Disk Utility.
- **Lepas**: tombol **Lepas** pada disk eksternal menawarkan dua pilihan. *Lepas saja* (unmount): volume hilang dari Finder tetapi disk tetap tercolok dan bisa dipasang lagi dari panel. *Keluarkan* (eject): semua volume di disk fisik itu dilepas dan disk dimatikan sehingga aman dicabut; disk baru muncul lagi setelah dicolok ulang. Disk internal tidak pernah diberi tombol ini.
- **Bila disk masih dipakai**: panel menolak melepas disk yang berisi data Docker (Colima) yang sedang berjalan atau yang sedang ditulisi backup; keduanya tidak bisa dipaksa. Bila aplikasi masih membuka berkas di disk itu, namanya ditampilkan; melepas tetap bisa dengan mencentang *Tetap lepas walau masih dipakai* dan mengetik `paksa`. Yang diperiksa hanya proses milik pengguna ini, jadi macOS masih bisa menolak bila proses sistem (misalnya Spotlight) memakai disk; coba lagi sebentar kemudian.
- **Keluarkan disk image**: berkas `.dmg` yang masih terpasang setelah memasang aplikasi punya tombol **Keluarkan**. Volumenya hilang dari Finder, sedangkan berkas `.dmg`-nya tidak dihapus. Bila aplikasi dari disk image itu masih terbuka, namanya ditampilkan; tutup dulu. Disk image yang dipasang sistem atau aplikasi di luar `/Volumes` tidak diberi tombol.

Melepas dan mengeluarkan perlu verifikasi ulang kata sandi, berjalan sebagai pekerjaan di latar, dan tercatat di Aktivitas. Dari Terminal: `macpanel sys drive list|check|mount|unmount|eject`.

### Tab Memori
Tab ini menjawab cukup atau tidak dalam satu kalimat (menurut tekanan memori macOS), lalu menampilkan pemakai terbesar dan layanan yang bisa dihentikan.

Swap dan pemegangnya ada di bagian bawah. Swap yang kecil hanya satu baris. Di atas 1 GB tampil swap terpakai dari total dan tabel paling banyak 8 proses yang memegang memori terkompresi atau swap (20 MB ke atas). Angkanya dari kolom CMPRS di `top`, tanpa sudo. macOS tidak memisahkan memori terkompresi dari swap tanpa akses root, jadi panel menyebutnya "terkompresi/swap" dan jumlahnya bisa melebihi swap terpakai. Tiap baris diberi jenis:

- **Layanan panel** (MySQL, MariaDB, PostgreSQL, Redis, PHP-FPM, Docker/Colima, 9Router, Uptime Kuma, dan lainnya; proses anaknya digabung jadi satu baris) punya tombol **Mulai ulang**, sama dengan tombol di halaman Aplikasi. Dialognya menyebut efeknya dan meminta verifikasi ulang kata sandi.
- **Aplikasi** milik Anda diberi saran untuk menutupnya bila tidak dipakai, tanpa tombol.
- **Proses macOS** (misalnya WindowServer, Finder, kernel_task) ditandai "Milik macOS, biarkan". Proses latar milik root di luar macOS (misalnya VPN) ditandai "Proses latar sistem, biarkan".

Swap di macOS tidak bisa dikosongkan paksa: isinya dibebaskan saat proses pemiliknya ditutup atau dimulai ulang. Sisa swap saat RAM longgar tidak memperlambat Mac. Dari Terminal: `macpanel mem swap`.

### Tab Paket
Tab ini dibuka pada paket yang **Dipasang langsung**. Pustaka dan paket lain yang ikut terpasang karena dibutuhkan ada di **Semua**. Saringan lain: **Ada pembaruan**, **Bisa dihapus**, **Ditahan** (paket yang versinya dikunci), lalu per jenis. Bila yang dicari hanya ada di luar saringan yang aktif, muncul tombol **Cari di semua paket**.

- **Perbarui ke ...** membuka halaman Pembaruan langsung pada paket itu; pembaruannya sendiri dijalankan di sana.
- Aplikasi Mac (cask) tidak diperbarui oleh panel. Barisnya hanya menyebut versi yang tersedia, dan **Rincian** memuat perintah `brew upgrade --cask <nama>` yang bisa disalin.
- **Rincian** juga memuat situs resmi, semua paket yang memakainya, dan arti *Ditahan*.
- Daftar disimpan 30 menit. **Periksa lagi** membaca ulang Homebrew, misalnya setelah memasang sesuatu dari terminal; **Muat ulang** di bilah atas hanya mengambil hasil yang tersimpan. Dari Terminal: `macpanel update inventory`.

#### Menghapus paket
Kolom **Aksi** di tiap baris berisi salah satu dari tiga hal:

- **Hapus**: hanya untuk alat CLI dan aplikasi Mac yang Anda pasang sendiri, tidak dipakai paket lain, versinya tidak dikunci, dan layanannya tidak berjalan.
- **Kelola di Aplikasi**: layanan yang ada di halaman Aplikasi; tombolnya membuka baris layanan itu. Layanan tidak dihapus dari tab ini.
- **Gembok dengan alasan**: misalnya *Dipakai MacPanel* (web server, database, PHP, Docker, DNS, Tailscale, tunnel, alat yang dipanggil MacPanel), *Ditahan*, *Masih dipakai paket lain*, atau *Pustaka*.

Daftar *Dipakai MacPanel* dihitung dari kode MacPanel sendiri, jadi alat yang baru dipakai fitur MacPanel otomatis ikut terkunci.

Sebelum menghapus, panel menampilkan pratinjau: paket yang dihapus, perkiraan ruang yang kembali, pustaka yang jadi tak terpakai, dan baris Brewfile yang ikut dihapus. Anda lalu mengetik nama paket dan memasukkan kata sandi ulang. Penghapusan tidak dipaksa: bila ternyata masih dipakai, Homebrew menolak. Untuk aplikasi Mac, data dan pengaturan aplikasi tetap ada. Bila paket tercatat di Brewfile, barisnya dihapus setelah penghapusan berhasil, dan salinan `Brewfile.bak-<waktu>` disimpan di sebelahnya.

Pustaka tidak dihapus satu per satu. Tombol **Bersihkan pustaka tak terpakai (N)** selalu ada dan aktif bila ada pustaka yang tidak dipakai lagi. Tombol ini menampilkan daftar dan ukurannya, lalu menjalankan `brew autoremove` setelah konfirmasi (ketik `autoremove`). Bila daftar berisi paket yang dipakai MacPanel, pembersihan ditolak. Bila ada paket terpasang yang memakai pustaka itu, paket tersebut diperiksa dengan `brew linkage --test` sesudahnya.

Dari Terminal: `macpanel pkg remove <nama> [--cask]` menampilkan rencana; tambahkan `--yes` untuk menjalankan. `macpanel pkg autoremove` bekerja dengan cara yang sama.

## Pembaruan
Halaman **Pembaruan** punya empat tab: **Tersedia**, **Celah paket**, **Masa dukungan**, dan **Versi MacPanel**.

Tab **Tersedia** langsung menampilkan hasil pemeriksaan terakhir beserta jamnya, juga setelah panel dimulai ulang. Bila hasil itu lebih dari 30 menit atau paketnya baru saja berubah, pemeriksaan baru berjalan di belakang dan daftarnya berganti sendiri. Dialog, pencarian, dan saringan yang sedang Anda pakai tidak berubah.

- Paket yang baru dipasang langsung keluar dari daftar.
- Paket yang keadaannya belum pasti, misalnya kuncinya baru dibuka, baru bisa dipasang setelah pemeriksaan berikutnya selesai.
- **Periksa lagi** menunggu hasil yang baru. Bila pemeriksaan gagal, daftar yang lama tetap ada dan halaman mengatakannya.

Semua yang bisa diperbarui dibagi dalam saringan bernama sama dengan menu samping:

| Saringan | Isi | Cara memperbarui |
|---|---|---|
| Versi baru | Seri baru runtime (misalnya Node 28, PHP 8.7) | Dipasang berdampingan; versi lama dan versi default tidak berubah. |
| Runtime | PHP, Python, Node, Go, pnpm dalam seri yang sama | Per paket. Berganti seri dianggap mayor: tombol **Buka di Runtime**. |
| Aplikasi | Layanan Homebrew (nginx, database, Redis, Mailpit, ...), aplikasi npm seperti 9Router, dan aplikasi dari katalog Docker | Per paket. Layanan dimulai ulang sebentar. Versi database dikunci; versi mayornya ditangani di halaman Database (tombol **Buka di Database**). Aplikasi npm: `package.json` dan data disimpan dulu, dikembalikan otomatis bila tidak sehat; versi mayor boleh dipilih dengan peringatan. |
| Alat | Program baris perintah yang Anda pasang sendiri (gh, composer, ...) | Per paket. Versi mayor boleh dipilih (**Upgrade (mayor)**) dengan peringatan dan tautan catatan rilis. |
| Pustaka | Dependensi yang dipasang Homebrew otomatis | Sekaligus lewat tombol **Perbarui N pustaka**. Tabel menyebut versi lama ke baru dan siapa yang memakainya. Bagian **Dilewati** menyebut alasannya: versi mayor, versinya dikunci, atau dipakai oleh paket yang dikunci. Pustaka yang dilewati hanya karena versi mayor (termasuk minor pada versi 0.x) punya tombol **Perbarui** sendiri: dialognya menyebut versi lama ke baru, program yang memakainya, dan tautan catatan rilis. |

Angka di saringan **Semua** adalah jumlah seluruh pembaruan, termasuk pustaka. Di sana pustaka diringkas menjadi satu baris (berapa yang siap dan berapa yang dilewati) dengan tombol ke saringan Pustaka. Setiap baris punya tautan ke halaman asalnya (Aplikasi, Runtime, Database, atau **Sistem > Paket**). Saringan yang kosong tidak ditampilkan.

**Versi dikunci** (di Homebrew disebut *pin*) berarti paket ditahan di versinya dan tidak ikut naik bersama paket lain. MySQL dan PostgreSQL dikunci sejak awal. Untuk memperbaruinya cukup tekan **Upgrade**: kuncinya dibuka sebentar lalu dipasang lagi. **Buka kunci** hanya perlu bila paket itu memang boleh ikut naik seterusnya. Bila sebuah pustaka dipakai paket yang dikunci, Homebrew tidak membangun ulang paket itu, sehingga paket bisa gagal jalan setelah pustakanya naik. Karena itu panel memeriksa lebih dulu: bila Homebrew sudah punya versi paket itu yang dibangun ulang untuk pustaka baru, keduanya diperbarui bersama (kuncinya dibuka sebentar lalu selalu dipasang lagi, juga saat gagal); bila belum ada, pustaka itu dilewati.

Ada satu pengecualian: pembaruan kecil yang menurut catatan Homebrew masih kompatibel. Panel mengunduh paket barunya tanpa memasangnya, lalu membandingkan pustakanya dengan yang dipakai sekarang: nama berkas sama, versi kompatibilitas tidak turun, dan semua fungsi lama masih ada. Bila terbukti, pustaka boleh naik; bila tidak, tetap ditahan. Perubahan perilaku di dalam fungsi tidak bisa dilihat dengan cara ini.

Paket lain bisa ikut tertahan. Contohnya PHP yang membutuhkan versi baru pustaka yang ditahan. Barisnya menyebutkan apa yang menahannya dan tidak punya tombol Upgrade; tunggu sampai Homebrew membangun ulang paket yang dikunci itu.

Sebelum Anda mengonfirmasi, dialog menampilkan **rencana**: paket yang diminta, semua paket lain yang ikut berubah, kunci versi yang dibuka sementara, layanan yang akan dimulai ulang, dan yang dilewati. Tepat sebelum berjalan, rencana itu dicocokkan dengan `brew upgrade --dry-run`; bila berbeda, tidak ada yang diubah.

Backup dibuat lebih dulu. Bila sudah ada backup lengkap dari satu jam terakhir, backup itu yang dipakai. Jadi beberapa pembaruan berurutan cukup dengan satu backup. Pembaruan yang menyentuh database selalu membuat backup baru. Bila disk backup tidak terpasang, dialog mengatakannya dan Anda harus mencentang persetujuan untuk melanjutkan tanpa backup. Pembaruan yang menyentuh database ditolak bila tidak ada backup yang memuat database itu.

Setelah pembaruan:

- linkage semua paket yang memakai paket yang naik diperiksa (`brew linkage --test`); yang rusak diperbaiki otomatis (paket yang dikunci hanya dilaporkan);
- versi lama dibersihkan hanya setelah semua sehat, jadi program yang masih memakai versi lama tidak rusak di tengah jalan;
- layanan yang sedang berjalan dan ikut berubah dimulai ulang lewat jalur yang sama dengan halaman Aplikasi (konfigurasi dengan alamat loopback, misalnya Mailpit dan Apache, tetap dipakai), lalu alamat dengarnya dibandingkan dengan sebelum upgrade. Bila melebar (misalnya dari 127.0.0.1 ke semua antarmuka), panel memulihkannya; bila tetap terbuka, layanan dihentikan;
- status pekerjaannya **Selesai**, **Sebagian berhasil** (sebagian paket naik, tetapi ada yang tertinggal, rusak, atau perlu dilihat), atau **Gagal** (tidak ada yang naik). Ini dinilai dari versi yang terpasang, bukan hanya dari kode keluar Homebrew.

Konfigurasi yang tidak ditimpa oleh upgrade: `nginx.conf`, `redis.conf`, `my.cnf`, dan konfigurasi Netdata di `/opt/homebrew/etc` tetap milik Anda (Homebrew menulis contoh `.default`). `www.conf` bawaan PHP-FPM yang dikembalikan Homebrew dinonaktifkan otomatis; Apache memakai konfigurasi sendiri di luar folder Homebrew.

Dari Terminal: `macpanel update check`, `macpanel update plan <target>` (rencana, hanya baca), `macpanel update apply <target>` (`--no-backup` bila disk backup tidak terpasang dan Anda setuju).

Pembaruan berjalan di latar belakang dan progresnya tampil di pojok kanan bawah. Setiap pembaruan meminta Anda mengetik ulang nama targetnya dan memverifikasi ulang kata sandi. Bila gagal, alasannya tampil satu baris di **Pekerjaan**; klik barisnya untuk log lengkap.

### Celah paket
Tab **Celah paket** mencocokkan paket composer, npm, dan pnpm di setiap proyek dengan daftar celah keamanan yang sudah diumumkan. Proyek dicari di folder situs, `~/Developer`, dan folder tambahan di backup, lewat berkas `composer.lock`, `package-lock.json`, dan `pnpm-lock.yaml`.

- Proyek yang paling mendesak ada di atas. Buka barisnya untuk melihat paketnya, tingkat celahnya, dan versi yang menutupnya. **Lihat celahnya** menampilkan judul dan tautan ke laporan aslinya.
- Paket yang hanya dipakai saat mengembangkan dipisah, karena tidak ikut ke server.
- Versi yang cocok belum berarti aplikasi Anda bisa diserang; itu bergantung pada bagian paket yang dipakai. Baca laporannya untuk memastikan.
- Panel tidak memperbarui paket proyek. Jalankan perintah yang ditampilkan di folder proyek, uji aplikasinya, lalu kirim seperti biasa.
- Celah kritis di paket yang ikut ke server muncul di Peringatan. Untuk proyek yang memang dibiarkan, pilih **Jangan ingatkan**.
- Pemeriksaan berjalan tiap minggu dan bisa dimatikan. Yang dikirim ke Packagist dan registry npm adalah nama dan versi paket, dari salinan berkas lock di folder sementara. Kode, `.env`, dan skrip proyek tidak disentuh, dan alamat registry milik proyek tidak dihubungi. Paket privat di composer dan npm disaring lebih dulu, jadi namanya tidak terkirim dan tidak diperiksa; di pnpm paket privat tidak bisa dibedakan, jadi namanya ikut.
- Tanpa internet, hasil terakhir tetap tampil dengan tanggalnya.

Dari Terminal: `macpanel audit list` dan `macpanel audit scan`.

### Masa dukungan
Tab **Masa dukungan** menyebut sampai kapan versi PHP, Node, Python, Go, database, Redis, dan Laravel yang ada di Mac ini mendapat perbaikan keamanan, dan apa yang memakainya. Peringatan muncul 30 hari sebelum versi yang dipakai berakhir; Laravel hanya ditampilkan di tab ini.

Tanggalnya berasal dari [endoflife.date](https://endoflife.date) dan ikut dalam setiap rilis MacPanel, jadi tidak ada yang diunduh. Versi yang tidak ada di daftar itu tidak ditampilkan.

### Pembaruan macOS
Bila macOS menemukan versi baru untuk dirinya sendiri, halaman ini menampilkannya di paling atas. Panel hanya memberi tahu dan tidak memasangnya, karena pemasangan butuh kata sandi Mac dan mulai ulang. Pasang lewat **Pengaturan Sistem > Umum > Pembaruan Perangkat Lunak**, sebaiknya setelah backup. Jam pengecekannya mengikuti jadwal macOS.

### Pembaruan otomatis
Kartu **Pembaruan otomatis** di atas daftar mati secara bawaan. Saat menyala, Mac ini memeriksa pembaruan tiap minggu (bawaan Minggu 04:00) atau tiap hari, lalu memasang yang aman saja. Pilihan **Beri tahu saja** memeriksa tanpa memasang apa pun.

Yang dianggap aman hanya alat baris perintah dari katalog resmi Homebrew, naik patch atau minor, dan rencananya tidak menyentuh layanan, runtime, database, alat jaringan atau container, komponen keamanan, atau pustaka yang dipakai salah satunya. Yang tidak dikenali dianggap tidak aman. Yang selalu menunggu Anda: database, PHP, Node, Go, Python dan pengelolanya, nginx, Apache, dnsmasq, Redis, Tailscale, Docker, mihomo, paket yang versinya dikunci, versi mayor, pustaka tersendiri, aplikasi Mac, aplikasi npm, macOS, dan MacPanel. Selama fitur ini menyala, tiap baris di daftar menyebutkan apakah ia akan dipasang otomatis dan alasannya bila tidak.

- **Backup.** Tanpa backup baru yang berhasil (36 jam untuk backup harian, lebih lama mengikuti jadwal backup Anda), tidak ada yang dipasang; Anda hanya diberi tahu.
- **Kegagalan.** Bila satu alat gagal, sisanya tidak dilanjutkan dan pemasangan berhenti sampai Anda menekan **Sudah saya periksa, lanjutkan**. Homebrew tidak punya tombol kembali ke versi lama, jadi panel tidak menjanjikannya.
- **Satu pekerjaan pada satu waktu.** Bila ada backup, pekerjaan panel, atau Homebrew yang sedang bekerja, atau ada layanan yang bermasalah, jadwalnya ditunda.
- **Mac sedang mati.** Jadwal yang terlewat dikejar sekali, sekitar lima menit setelah Anda login, berapa pun jadwal yang terlewat. Setelah listrik padam, Mac menunggu di layar masuk dan pengejaran baru terjadi sesudah login itu, juga bila disk FileVault sudah dibuka lewat SSH (lihat **Mac tidak terjangkau setelah dimulai ulang**). Saat tidur, jadwal dikejar setelah Mac bangun.
- **Tanpa internet.** Dicoba lagi tiap 15 menit selama sekitar 12 jam Mac menyala, lalu menunggu jadwal berikutnya.
- **Pemberitahuan.** Satu ringkasan per jalan lewat notifikasi ponsel bila Anda menyalakannya, apa pun tingkat peringatan yang dipilih di sana. Pembaruan yang sama tidak diberitahukan dua kali.

Jam jadwal bersifat perkiraan: penjadwal memeriksa tiap lima menit. Penjadwalnya LaunchAgent pengguna `com.macminiops.auto-update`, tanpa `sudo`, dan dihapus saat sakelar dimatikan atau MacPanel dilepas. Dari Terminal: `macpanel update auto status`, dan `macpanel update auto preview` untuk melihat penilaian tiap pembaruan sekarang tanpa mengubah apa pun.

### Versi MacPanel
Tab **Versi MacPanel** menampilkan versi sekarang, kapan versi itu dipasang di Mac ini, dan apakah ada yang lebih baru.

- **Yang baru** muncul bila ada versi baru. Isinya bisa dibaca sebelum memasang. Bila beberapa versi terlewat, perubahan semuanya ditampilkan.
- **Riwayat versi** berisi semua versi dan perubahannya, dengan waktu pemasangannya di Mac ini. Pembaruan yang gagal atau terputus ikut tercatat. Pemasangan lewat Terminal juga tercatat.
- Riwayat mulai dicatat sejak MacPanel 1.8.0. Yang lebih lama diambil dari log panel bila masih ada, jadi bisa tidak lengkap.
- Bila catatan sebuah versi belum ada dalam bahasa Anda, versi itu tampil dalam bahasa lain dengan keterangan.

Setelah pembaruan berhasil, tab **Tersedia** menampilkan tautan **Lihat yang baru** sampai Anda membuka atau menutupnya, paling lama 7 hari.

Nomor versi juga ada di bagian paling bawah menu samping dan di kartu **Tentang MacPanel** (Pengaturan), beserta tombol salin untuk laporan masalah. `v0.2.0` berarti tepat rilis itu, `v0.2.0-3-g1ef14f4` tiga commit sesudahnya, dan akhiran `-dirty` berarti kode di `~/MacPanel/server/panel` diubah sebelum dibangun. Halaman masuk tidak menyebut versinya.

Panel memeriksa versi baru dua kali sehari dengan `git fetch`. Bila ada, lonceng peringatan menyebutnya, dan kartu di bagian atas halaman ini menampilkan tombol **Perbarui MacPanel** beserta tautan **Lihat yang baru**. Tidak ada yang dipasang sebelum Anda menekan tombol itu.

Yang terjadi sesudahnya:

1. Versi baru diunduh siap pakai dari halaman rilisnya dan diperiksa, di folder terpisah. Bila belum ada di sana atau unduhannya gagal, versi itu dirakit di Mac ini kalau Go, Node, dan pnpm terpasang, dan itu perlu beberapa menit. Panel yang sekarang tetap bisa dipakai.
2. Pekerjaan panel yang sedang berjalan ditunggu sampai selesai.
3. Versi lama, konfigurasi nginx dari MacPanel, dan database panel disimpan di `~/.config/macminiops/self-update/previous`.
4. Versi baru dipasang dan panel dimulai ulang sebentar. Halaman ini tersambung dan memuat ulang sendiri.
5. Panel yang baru diperiksa. Bila tidak menjawab, versi lama dikembalikan otomatis dan halaman ini menyebut sebabnya.

Situs, database, dan akun tidak ikut berhenti. Berkas nginx yang Anda ubah sendiri tidak ditimpa: versi barunya disimpan di sebelahnya dengan akhiran `.new`.

Pembaruan ditolak sebelum mulai bila masih ada pekerjaan yang berjalan, ruang kosong kurang dari 1 GB (3 GB bila harus dirakit di sini), atau kode di `~/MacPanel/server/panel` pernah Anda ubah; pesannya menyebut berkasnya. Bila Mac mati di tengah jalan, tekan tombolnya lagi.

Bila halaman ini menyebut versi siap pakainya belum bisa diunduh, coba lagi beberapa menit kemudian: tepat sesudah rilis, berkasnya bisa saja belum sampai. Paket yang tidak lolos pemeriksaan tidak pernah dipakai dan tidak diganti dengan merakit sendiri; sebabnya ada di log pembaruan. Salinan yang mengikuti cabang `main` selalu dirakit.

Dari Terminal: `macpanel update panel` menampilkan versinya dan hasil pembaruan terakhir, `macpanel update apply panel` memulainya. `macpanel update panel --notes` mencetak catatan versi terbaru yang sudah diambil (JSON), tanpa internet. Log ada di `~/Library/Logs/macminiops-self-update.log`. Bila panel tidak bisa dibuka sama sekali: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`.

# Akun dan keamanan

## Pengaturan umum
Menu **Pengaturan** (grup Sistem) dibagi ke dalam lima tab.

**Umum**
- **Nama panel**: tampil di halaman masuk, menu samping, dan judul tab. Hanya admin yang dapat mengganti.
- **Tema**: Ikuti sistem, Terang, atau Gelap untuk perangkat yang dipakai (disimpan di browser). Admin juga dapat menetapkan tema bawaan untuk perangkat yang belum memilih.
- **Gaya** (kartu Tampilan): enam tampilan siap pakai (Studio sebagai bawaan, Konsol yang netral, Repo dengan kotak berbilah judul, Mainframe yang bersudut siku, Terakota, dan Laut Malam), masing-masing dengan versi terang dan gelap. Gaya hanya mengubah warna, huruf, dan bentuk; letak menu dan fungsi tidak berubah. Perangkat yang sudah pernah memilih gaya tetap memakai pilihannya.
- **Warna aksen**: pilih dari delapan warna atau warna sendiri. Warna disesuaikan otomatis (lebih gelap atau lebih terang) agar teks tetap terbaca di gaya dan mode yang dipilih, jadi warna apa pun aman dipakai. Pilihan gaya, aksen, dan mode disimpan di browser perangkat itu saja.
- **Logo panel dan favicon**: pilih salah satu dari 17 ikon (mengikuti warna aksen) atau unggah gambar sendiri (PNG, JPG, atau WebP, maksimal 2 MB). Gambar dipotong persegi dan dikecilkan ke 128 px; SVG tidak diterima. Logo tampil di menu samping dan halaman masuk, dan ikon tab browser (favicon) ikut berubah. Disimpan di browser perangkat itu saja.
- **Kesehatan pemasangan**: bagian MacPanel yang sudah siap dan yang masih perlu Anda bereskan.

**Domain**
- **Domain lokal**: akhiran alamat situs, dan **Domain publik** untuk membuka situs ke internet dengan domain sendiri (lihat bab Website).

**Notifikasi**
- **Notifikasi ponsel**, **Telegram**, **ringkasan mingguan**, dan **ambang peringatan** suhu dan memori (lihat bab Pemantauan).

**Token API**
- Token untuk agen AI dan otomasi (lihat bab API dan agen AI).

**Tentang**
- Nomor versi MacPanel dan cara melepasnya.

Nama tampilan, avatar, kata sandi, dan 2FA ada di **Profil saya** (menu profil di pojok kanan atas). Sesi aktif, riwayat login, dan perangkat tepercaya ada di halaman **Keamanan**.

Nama, tema bawaan, dan lama sebelum panel keluar sendiri juga dapat diatur dari Terminal Mac ini. Program `panel` tidak ada di PATH, jadi buat dulu aliasnya (berlaku untuk semua perintah `panel` di panduan ini):
```
alias panel=~/MacPanel/server/panel/panel
panel settings get
panel settings set name "Nama Panel"
panel settings set theme system|light|dark
panel settings set session-idle 15|30|60|240|720   # menit
```

## Login
- Kata sandi disimpan dengan argon2id.
- Percobaan salah dibatasi per 15 menit: 5 untuk satu akun dari satu alamat IP, 20 untuk satu akun dari semua alamat, dan 10 dari satu alamat IP. Kode 2FA dibatasi 5 kali per akun. Perangkat tepercaya dan sesi yang sudah masuk punya hitungan sendiri, jadi tebakan dari tempat lain tidak menguncinya. Mengganti kata sandi akun itu membuka kuncinya.
- Panel keluar sendiri setelah 30 menit tidak disentuh, dan paling lama 12 jam sejak masuk. Admin dapat mengubah lamanya di halaman **Keamanan**.
- Satu menit sebelumnya muncul peringatan dengan tombol **Tetap masuk**. Mengetik atau mengeklik di tab panel yang lain ikut dihitung. Pekerjaan yang sedang berjalan tidak terputus, dan setelah masuk lagi halaman yang tadi dibuka tampil kembali.
- Bila 2FA menyala, kode TOTP (Google Authenticator atau sejenisnya) diminta saat login. Setiap kode hanya dapat dipakai sekali.
- Saat pengaturan awal, kode QR berisi kunci 2FA dan 10 recovery code ditampilkan **sekali**. Simpan recovery code di tempat aman (pengelola kata sandi). Satu recovery code hanya berlaku sekali.

## Menyalakan dan mematikan 2FA
Di **Profil saya**, kartu *Verifikasi dua langkah (2FA)*:
- **Mematikan** membutuhkan kata sandi dan kode 6 digit (atau satu recovery code) saat ini. Semua sesi lain dikeluarkan dan semua perangkat tepercaya dicabut. Setelah itu akun masuk hanya dengan nama pengguna dan kata sandi.
- **Menyalakan** meminta kata sandi ulang, lalu menampilkan kode QR dengan kunci baru. Pindai dengan aplikasi autentikator di ponsel, lalu ketik kode 6 digit yang muncul di sana. Setelah aktif, 10 recovery code baru tampil **sekali**; kode lama tidak berlaku.
- **Panel dibuka di ponsel yang sama** dengan aplikasinya, jadi tidak ada yang bisa dipindai: tekan **Salin** di sebelah kunci, lalu di aplikasi pilih "Enter a setup key" (jenis berbasis waktu).
- Mematikan 2FA menurunkan keamanan. Disarankan hanya bila akses panel sudah dibatasi jaringan privat dan Anda menerima risikonya.

Dari Terminal Mac ini:
```
alias panel=~/MacPanel/server/panel/panel
panel user 2fa off <nama>
panel user 2fa on <nama>       # menampilkan kode QR, kunci, dan recovery code sekali
panel user passwd <nama>       # ganti kata sandi; semua sesi dicabut
```
Kode QR di Terminal butuh jendela yang cukup lebar; di jendela yang sempit hanya kuncinya yang tampil. Tambahkan `--lang en` untuk keluaran berbahasa Inggris.

## Perangkat tepercaya
Pada login lengkap, centang **Percayai perangkat ini**. Perangkat itu lalu cukup memakai nama pengguna dan kata sandi selama 30 hari.
- Setiap akun memiliki maksimum 10 perangkat tepercaya.
- Sesi baru dari perangkat tepercaya tetap meminta verifikasi ulang kata sandi untuk aksi berbahaya.
- Cabut satu atau semua perangkat di halaman **Keamanan**. Mengganti kata sandi atau menghapus akun mencabut semuanya.
- Risiko: orang yang memegang perangkat tepercaya sekaligus kata sandi dapat masuk tanpa kode 2FA sampai perangkat itu dicabut.

## Halaman Keamanan
Menu **Keamanan** (grup Akses dan keamanan) memuat empat kartu. Profil hanya menautkan ke sini.

**Sesi aktif.** Setiap browser yang sedang masuk ke akun Anda: browser dan sistem operasi, nama perangkat di Tailscale Anda bila dikenal, IP, waktu masuk, dan terakhir aktif. Sesi yang sedang Anda pakai bertanda **Perangkat ini**; untuk mengakhirinya gunakan **Keluar** di menu profil. **Keluarkan** mengakhiri satu sesi lain, **Keluarkan semua kecuali ini** mengakhiri semuanya. Keduanya meminta kata sandi ulang bila belum diverifikasi 15 menit terakhir, dan tercatat di Aktivitas.

Di bawah daftar, admin memilih **Keluar sendiri setelah**: 15 menit, 30 menit (bawaan), 1 jam, 4 jam, atau 12 jam. Pilihan ini berlaku untuk semua akun, langsung juga untuk sesi yang sedang berjalan, dan meminta kata sandi ulang.

**Riwayat login.** Catatan 90 hari terakhir dari jejak audit: berhasil (kata sandi + 2FA, tanpa 2FA, atau perangkat tepercaya), kata sandi salah, kode 2FA salah, diblokir karena terlalu banyak percobaan, dan keluar. Saring menurut hasil; daftar dimuat per 25 catatan. Tiap baris menampilkan waktu, hasil, nama akun yang dicoba, IP beserta nama perangkat Tailscale, dan browser. Admin melihat semua akun, termasuk nama akun yang dicoba tetapi tidak ada; akun hanya-baca melihat riwayatnya sendiri. Catatan lama (sebelum fitur ini) tidak punya data browser dan menampilkan `-`.

**Perangkat tepercaya.** Sama seperti di atas: cabut satu atau semua.

**Perangkat yang boleh membuka panel** (khusus admin). Membatasi panel ke perangkat Tailscale yang dicentang; perangkat lain di Tailscale Anda mendapat 403 dari nginx. Mac ini dan akses lokal (127.0.0.1, ::1) selalu diizinkan. Penjagaan:
- Perangkat yang sedang Anda pakai tidak bisa dicabut dari daftar (supaya tidak terkunci), dan daftar tidak boleh kosong.
- Menyimpan meminta kata sandi ulang. Berkas lama disimpan sebagai cadangan bertanggal di folder nginx (10 terbaru), daftar baru ditulis atomik, lalu `nginx -t` dan reload dijalankan. Bila salah satunya gagal, berkas lama dipulihkan otomatis.
- Perubahan tercatat di Aktivitas (`panel_access_set`, atau `panel_access_enable` saat pertama diaktifkan).
- Bila panel masih memakai pembatas Tailscale umum, kartu berstatus **Belum aktif**: semua perangkat di Tailscale Anda tercentang, dan tombol **Aktifkan** mengganti pembatas di config panel dengan daftar ini (dengan penjagaan yang sama).
- Bila daftar perangkat Tailscale tidak terbaca, atau config panel tidak dikenali, kartu hanya menampilkan keadaan dan tidak mengubah apa pun.
- Alamat di daftar yang bukan perangkat di Tailscale Anda saat ini (mis. perangkat yang sudah dihapus dari Tailscale) tampil terpisah dan bisa dipertahankan atau dibuang.

### Peringatan login
Peringatan muncul di tombol **Peringatan** pada bilah atas dan, bila notifikasi aktif, dikirim ke ponsel:
- **Percobaan login gagal berulang**: 5 atau lebih kata sandi atau kode 2FA salah dalam 15 menit (semua akun). Bila ada percobaan yang ditolak karena terkunci, peringatannya menjadi penting. Hilang sendiri setelah 15 menit tanpa percobaan baru.
- **Login dari perangkat baru**: login berhasil dari IP yang belum pernah dipakai akun itu. Hanya sekali per perangkat; login pertama sebuah akun menjadi patokan, dan riwayat login lama dari jejak audit dihitung sebagai perangkat yang sudah dikenal. Tampil 24 jam, atau sampai Anda memilih **Ini saya** (**Dikenali** untuk akun lain) di halaman Keamanan.

## Verifikasi ulang untuk aksi berbahaya
Aksi seperti menghapus situs atau database, melihat kredensial, mengubah konfigurasi, dan memasang aplikasi meminta **kata sandi ulang**. Setelah benar, aksi lain berlaku tanpa bertanya lagi selama 15 menit. Tebakan salah kena pembatasan yang sama dengan login. Aksi penghapusan juga meminta Anda mengetik ulang nama.

## Peran
Peran menentukan apa yang boleh dilakukan sebuah akun. Situs dan databasenya dipilih di tiap akun.

Dua peran bawaan tidak bisa diubah:
- **Admin**: semua aksi.
- **Hanya-baca** (`viewer` di Terminal): hanya melihat; tidak dapat mengubah apa pun, tidak melihat kredensial, dan tidak membaca log aplikasi, worker, cron, atau container. Tombol dan isian yang mengubah sesuatu tetap terlihat, tetapi tidak bisa ditekan; alasannya ada di spanduk atas halaman. Mencari, menyaring, membuka, menyalin, dan memuat ulang tetap bisa. Di Aktivitas terlihat semua kegiatan kecuali login akun lain. Percobaan masuk dengan nama yang salah ketik juga tidak terlihat, karena isinya bisa berupa kata sandi. Akun hanya-baca tetap dapat mengelola akunnya sendiri: profil, kata sandi, 2FA, sesi, dan perangkat tepercaya.

### Peran buatan sendiri
Buka **Pengguna**, tab **Peran**, lalu **Buat peran**. Mulai dari peran kosong atau salin yang sudah ada, nyalakan haknya, lalu pilih peran itu saat menambah atau mengelola akun. Dua contoh sudah tersedia dan boleh diubah atau dihapus: **Pengelola** dan **Deploy**.

| Hak | Yang boleh dilakukan |
|---|---|
| **Lihat situs, log, dan trafik** | Membuka halaman situs yang dipilih. Hak Website lain memerlukan hak ini |
| **Deploy** | Mengambil kode terbaru dan menjalankannya, mengembalikan versi lama, menyiapkan Laravel |
| **Pengaturan dan config nginx** | Domain, versi PHP, akses, rewrite, SSL, halaman galat, mode perawatan, config nginx, menjeda situs |
| **Isi .env** | Membaca dan mengubah `.env` |
| **Salinan uji** | Membuat, memperbarui, dan menghapus salinan di tab Cabang |
| **Webhook** | Mengatur deploy otomatis. Memerlukan hak Deploy, karena setiap push menjalankan deploy |
| **Antrean** | Melihat job Laravel yang gagal, mencobanya lagi, atau menghapusnya |
| **Backup dan restore** | Membuat dump database dan memulihkannya |
| **Kata sandi dan pengguna database** | Melihat dan mengganti kata sandi, mengurus pengguna database |
| **Lihat catatan login semua akun** | Tanpa hak ini yang terlihat hanya catatan login sendiri |

- Yang tidak termasuk peran tidak ditampilkan: akunnya hanya melihat menu, tab, dan tombol yang boleh ia pakai.
- Bila hak sebuah peran diubah, akun yang memakainya harus masuk lagi.
- **Nonaktifkan peran** mengeluarkan semua akunnya, dan mereka tidak bisa masuk sampai peran itu diaktifkan lagi. Hak, situs, dan databasenya tetap tersimpan. Peran yang masih dipakai tidak bisa dihapus.
- Hak baru dari versi berikutnya selalu mulai mati di peran yang sudah ada.

Batas yang berlaku untuk semua peran buatan sendiri:
- **Selalu khusus admin:** akun dan peran, menambah, menghapus, dan mengkloning situs, membuka situs ke internet, **Sedang diserang**, isolasi, WAF, jaringan, sambungan keluar salinan uji, kunci SSH, worker dan cron, serta pembaruan.
- Jenis, folder, dan port situs terkunci, juga di Config nginx dan saat memulihkan versi lama; domain baru di luar akhiran lokal hanya bisa ditambahkan admin.
- Menyalin isi database ke salinan uji dan mengembalikan database hanya bisa untuk database yang Anda pilihkan, walau `.env` menyebut database lain.
- Akunnya tidak punya token API.

Hak bertanda **Berisiko** hanya untuk orang yang Anda percaya. Deploy menjalankan kode proyek dengan akun Mac Anda, jadi orang yang bisa mengubah kodenya bisa membaca berkas lain di Mac ini. Isolasi situs mempersempit ini, tetapi tidak untuk situs statis: build-nya selalu berjalan tanpa isolasi. Saat memilih situs untuk sebuah akun, situs yang belum terisolasi diberi tanda.

Akun **Operator** dari versi sebelum 1.18.0 mendapat peran **Pengelola**, dengan hak, situs, dan database yang sama. Bila panel dikembalikan ke versi sebelum itu, hak dan peran nonaktif tidak dikenal: akunnya menjadi operator penuh untuk situs yang dipilihkan, dan akun yang perannya nonaktif bisa masuk lagi. Nonaktifkan dulu akunnya bila itu tidak boleh terjadi.

## Mengelola pengguna
Menu **Pengguna** (khusus admin):
- **Tambah pengguna**: pilih nama, peran, dan bila perannya buatan sendiri, situs dan databasenya. Panel membuat **kata sandi sementara** (tampil sekali), atau Anda mengisinya sendiri (minimal 12 karakter). Berikan lewat jalur aman.
- Tiap akun menampilkan **login terakhir** dan jumlah **sesi aktif** (sesi yang belum kedaluwarsa dan belum melewati batas tidak disentuh).
- Saat masuk pertama, akun baru hanya dapat **mengganti kata sandi** (dan menyiapkan 2FA); semua menu lain terkunci sampai kata sandi diganti. Akun baru belum memakai 2FA; pemiliknya menyalakannya sendiri di Profil saya.
- **Kelola** akun: ubah peran, nonaktifkan atau aktifkan, reset kata sandi (sementara, wajib diganti), matikan 2FA (mis. ponsel hilang), dan hapus (ketik ulang nama).
- Mengubah peran, mereset, atau menonaktifkan mengeluarkan semua sesi dan mencabut token dan perangkat tepercaya akun itu.
- Penjagaan: tidak dapat dilakukan pada akun sendiri, dan harus selalu tersisa minimal satu admin aktif.
- Semua aksi butuh verifikasi ulang, tercatat di Aktivitas (tanpa kata sandi), dan tidak tersedia lewat token API.

## Mengelola akun (dari Terminal Mac ini)
```
alias panel=~/MacPanel/server/panel/panel
panel user add [--role admin|viewer] <nama>
panel user list
panel user role <nama> admin|viewer
panel user rename <lama> <baru>
panel user disable|enable <nama>
panel user reset <nama>        # kata sandi sementara, tampil sekali
panel user remove <nama>
panel audit verify
```
Penambahan akun menampilkan kode QR, kunci, dan recovery code sekali saja. Ganti kata sandi Anda sendiri di **Profil saya**.

Peran buatan sendiri tidak bisa dipilih dari Terminal: pilih di menu **Pengguna**, karena situs dan databasenya juga dipilih di sana. `panel user role` mengakhiri semua sesi akun itu dan mencabut token API-nya. `panel token create` hanya menerima akun admin dan hanya-baca, dan token untuk akun hanya-baca selalu bertingkat `read`.

## WAF
Menu **WAF** menampilkan permintaan mencurigakan ke situs Anda: jenisnya, alamat IP, situs, dan waktunya. Aturannya mengenali pencarian berkas rahasia (`.env`, `.git`), SQL injection, penyisipan skrip, percobaan keluar dari folder situs, percobaan menjalankan perintah, dan alat pemindai.

Di tab **Per situs**, pilih apa yang terjadi dengan serangan yang dikenali aturan itu:

- **Catat saja** (bawaan): serangan dicatat di Ringkasan, tetapi tidak ditolak. Bila beberapa hari tidak ada permintaan wajar yang ikut tercatat, ubah ke **Blokir**.
- **Blokir**: serangan ditolak dan dicatat.
- **Mati**: serangan tidak diperiksa, dan batas per pengunjung serta batas login tidak berlaku. Daftar blokir tetap berlaku, dan kunjungannya tetap masuk Analitik.

Yang lain di menu ini:

- **Batas per pengunjung** menolak (429) IP yang meminta lebih cepat dari pilihan Anda. **Batasi percobaan login** mengizinkan 10 kiriman per menit ke halaman login yang umum.
- Tab **Daftar blokir** berisi siapa yang Anda tolak atau izinkan sendiri. Daftar ini berlaku langsung, apa pun pilihan di **Per situs**, di semua situs atau hanya di situs yang Anda pilih. Tekan **Tambah ke daftar** untuk mengisinya. Memblokir hal yang sama untuk situs lain menambahkan situsnya ke baris yang sudah ada. Tiap baris menyebut berapa permintaan yang ditolaknya. Yang bisa diblokir:
  - **Alamat IP** atau rentang. Alamat bisa juga **selalu diizinkan**: tidak diperiksa aturan dan tidak dibatasi. Satu alamat bisa punya dua keputusan: satu untuk semua situs dan satu untuk situs tertentu, misalnya diblokir di semua situs tetapi diizinkan di `toko`. Di situs itu, keputusan untuk situs tertentu yang menang. Tiap keputusan punya baris sendiri, dan **Keluarkan** hanya menghapus baris itu. Mac ini sendiri tidak bisa diblokir, dan alamat perangkat yang sedang Anda pakai hanya bisa diblokir di situs yang dipilih.
  - **Browser (user agent)**: cukup sebagian namanya, misalnya `AhrefsBot`. Cocok untuk bot, tetapi nama ini mudah dipalsukan.
  - **Alamat halaman**: `/admin` menutup halaman itu dan semua di bawahnya, `/*.sql` menutup semua berkas `.sql`. IP yang selalu diizinkan tetap bisa membukanya.
  - **Negara**: blokir satu negara, atau pilih **Hanya ini yang boleh masuk**. Negara hanya diketahui untuk pengunjung lewat akses publik, karena Cloudflare yang menyebutkannya.
  - MAC address tidak bisa dipakai: alamat itu tidak pernah dikirim lewat internet.
- **Pengunjung terbaru** menampilkan alamat yang benar-benar membuka situs Anda dalam 24 jam terakhir, dengan tombol **Blokir**. Pakai daftar ini, bukan alamat dari situs seperti whoer.net: di sana Anda bisa terlihat memakai IPv4, sedangkan situs Anda didatangi lewat IPv6. Lewat `.lab`, yang terlihat adalah alamat Tailscale perangkat.
- Untuk pengunjung dengan alamat IPv6, tombol **Blokir** menawarkan rentang /64-nya lebih dulu, karena satu perangkat sering berganti alamat di dalamnya. Bila Anda mengetik sendiri alamatnya di tab **Daftar blokir**, hanya alamat itu yang diblokir; tulis rentangnya bila perlu, misalnya `2001:db8:1:2::/64`. Alamat VPN seperti WARP dipakai bersama dan berganti-ganti, jadi memblokirnya tidak menahan seseorang untuk selamanya.
- Tanda **Belum dijaga** berarti sebuah situs memakai pengaturan nginx sendiri dan terlewat dari WAF. Tekan **Jaga situs ini**: satu baris ditambahkan ke pengaturannya, nginx mengujinya, dan salinan lamanya disimpan.
- **Pengaturan WAF yang lama rusak** muncul bila berkas pengaturannya, atau sebagian isinya, tidak bisa dibaca, misalnya karena salah sunting. Bagian yang masih benar tetap dipakai, dan salinan yang lama disimpan di alamat yang disebut di situ. Periksa daftar blokir dan pengaturan per situs, lalu isi lagi yang hilang; peringatannya hilang setelah Anda menambah isi daftar atau menekan **Tutup**.
- **Cari nomor permintaan** (tab **Ringkasan**): pengunjung yang ditolak melihat nomor di halamannya. Masukkan di sini untuk tahu alamat, halaman, dan sebab penolakannya. Nomor bisa dicari selama log mentahnya masih disimpan.
- Lewat akses publik, IP yang dilihat adalah IP pengunjung yang asli.
- Panel tidak ikut dijaga, supaya Anda tidak terkunci di luar.
- Tab **Ringkasan** memuat grafik yang ditolak dan yang dicatat, menurut jenis, situs, IP, negara, dan halaman yang paling sering dicoba. Lamanya disimpan diatur di **Analitik**.

### Isi formulir
Aturan di atas hanya melihat alamat halaman dan nama browser. Yang dikirim pengunjung lewat formulir diperiksa terpisah, dan hanya di alamat publik. Begitu sebuah situs dibuka ke internet, pemeriksaannya menyala sendiri dalam pilihan **Catat saja**. Ini tidak pernah pindah ke **Blokir** sendiri, juga bila aturan WAF situs itu sudah **Blokir**.

Pengaturannya ada di tab **Publik** tiap situs, kartu **Isi formulir**. Ringkasan semua situs ada di **WAF > Per situs**.

- **Catat saja**: yang mirip serangan dicatat, tetapi tetap sampai ke aplikasi.
- **Blokir**: yang mirip serangan ditolak sebelum sampai ke aplikasi. Pengunjung yang ditolak melihat nomor permintaan.
- **Mati**: isi formulir tidak diperiksa.

**Pindah ke Blokir.** Formulir yang wajar pun bisa mirip serangan, misalnya editor tulisan yang mengirim HTML. Karena itu, lihat dulu **Siap memakai Blokir?** di kartu itu:

1. Di **Yang ditemukan** ada satu baris untuk tiap halaman, kolom, dan jenis temuan. Isi yang dikirim pengunjung tidak pernah dicatat, hanya nama kolomnya. Tanda `*` berarti nomor atau kode yang berganti-ganti, misalnya nomor baris saat mengimpor data.
2. Bila sebuah baris memang dari situs Anda, tekan **Izinkan**. Pilih **Temuan ini saja**, atau **Semua isi halaman ini** untuk halaman yang tidak perlu diperiksa sama sekali. Yang sudah diizinkan ada di **Yang Anda izinkan**, dan **Periksa lagi** membatalkannya.
3. Tunggu sampai sudah diperiksa 7 hari dan tidak ada lagi yang akan ditolak, lalu tekan **Ubah ke Blokir**.

**Yang tidak diperiksa.** Kiriman ini diteruskan ke aplikasi, dan sebagian dihitung di **Diteruskan tanpa diperiksa**:

- kiriman di atas 128 KB
- isi berkas yang diunggah
- isi pesan WebSocket
- isi yang terkompresi
- kiriman dengan lebih dari 5.000 kolom, atau yang datang saat pemeriksanya sibuk

**Bila pemeriksanya berhenti**, situs tetap terbuka dan isi formulirnya sampai ke aplikasi tanpa diperiksa, juga dalam pilihan **Blokir**. Panel menyalakannya lagi. Bila itu tidak berhasil, Anda mendapat peringatan.

**Bila pemeriksanya macet**, panel mengetahuinya dengan memeriksanya tiap 15 detik, lalu memulainya ulang. Sampai saat itu pengunjung bisa menunggu sedikit: paling lama sekitar 2 detik per kiriman dalam pilihan **Blokir**, dan 0,2 detik dalam pilihan **Catat saja**. Sesudah itu kirimannya diteruskan tanpa diperiksa.

WAF menahan serangan yang umum. Aplikasi yang punya celah tetap tidak aman dan perlu diperbaiki.

Pemeriksanya memakai Coraza dengan aturan OWASP Core Rule Set.

### Blokir otomatis
Alamat yang menyerang situs publik diblokir sendiri selama 1 jam, atau 24 jam bila menyerang lagi dalam 7 hari. Ini menyala dari awal, dan berlaku apa pun pilihan di **Per situs**. Pengaturannya ada di tab **Daftar blokir**, kartu **Blokir otomatis**.

- **Batasnya** 20 tanda serangan dalam 5 menit. Pilih 10 bila ingin lebih ketat, atau 50 bila lebih longgar.
- **Yang dihitung**: serangan yang dikenali aturan, isi formulir yang mirip serangan, login yang gagal, dan halaman yang tidak ada atau yang Anda tutup. Halaman yang sama dihitung sekali, kecuali login. Gambar dan berkas gaya yang hilang tidak dihitung, begitu juga mesin pencari yang membuka halaman lama.
- **Isi formulir** dihitung dalam pilihan **Catat saja** dan **Blokir**. Supaya orang yang menulis artikel tidak ikut diblokir:
  - Yang dihitung adalah kiriman dengan macam temuan baru, yaitu yang belum dikirim alamat itu dalam 5 menit terakhir. Orang yang menulis mengulang temuan yang sama, sedangkan alat serang terus mencoba yang lain.
  - Alamat diblokir sesudah 10 kiriman seperti itu dalam 90 detik, apa pun batas yang dipilih. Bila ada tanda lain, formulir mengisi paling banyak setengah dari batas.
  - Temuan di isian yang lebih panjang dari 100 huruf tidak dihitung, karena alat serang mengirim isian pendek. Dalam pilihan **Blokir** kirimannya tetap ditolak.
  - Yang sudah Anda izinkan tidak dihitung.
  - Temuan yang sama dari sedikitnya 3 pengunjung pada 2 hari yang berbeda, yang tidak melakukan hal mencurigakan lain, ditandai **Kemungkinan isi biasa** dan tidak dihitung lagi. Tanda ini tidak membuka apa pun: kirimannya tetap dicatat, dan tetap ditolak dalam pilihan **Blokir** sampai Anda mengizinkannya.
- **Yang tidak pernah diblokir otomatis**: kunjungan lewat alamat `.lab` atau Tailscale, dan alamat yang Anda pilih **selalu diizinkan**.
- Untuk IPv6 yang diblokir adalah rentang /64-nya, karena satu perangkat sering berganti alamat di dalamnya.

Tekan **Kelola** di sebuah alamat untuk melihat apa yang dilakukannya. Untuk formulir yang tampil adalah halaman, nama kolom, dan jenisnya, bukan isinya. Lalu pilih:

| Tombol | Akibatnya |
|---|---|
| **Buka blokir** | Bisa membuka situs lagi. Hitungannya mulai dari nol, dan ia diblokir lagi bila menyerang lagi |
| **Selalu izinkan** | Tidak akan diblokir otomatis, tidak diperiksa aturan, dan tidak dibatasi. Untuk alamat yang Anda kenal, misalnya kantor |
| **Blokir tetap** | Pindah ke daftar blokir dan tidak berakhir sendiri |

Mematikan blokir otomatis langsung membuka semua alamat yang sedang diblokirnya. Daftar blokir Anda sendiri tidak berubah.

#### Internet rumah Anda
HP atau laptop di rumah yang membuka alamat publik situs Anda datang dari alamat internet rumah, sama seperti pengunjung lain. Sakelar **Jangan blokir internet rumah ini** menjaga supaya alamat itu tidak ikut diblokir otomatis. Sakelar ini menyala dari awal.

- **Kapan panel bertanya**: hanya saat akan memblokir seseorang, atau saat Anda menekan **Periksa sekarang**. Panel menanyakan ke Cloudflare alamat IPv4 mana yang dipakai Mac ini, lalu mengingat jawabannya 10 menit. Tidak ada data lain yang dikirim, juga bukan alamat pengunjung.
- **Selama proxy panel dengan pilihan Semua aplikasi menyala**, pertanyaan ini saja keluar langsung lewat internet rumah, karena lewat proxy yang terlihat adalah alamat proxy itu. Tujuannya hanya `1.1.1.1`, tanpa pencarian nama. Aplikasi lain tetap lewat proxy.
- **Bila alamatnya tidak bisa diperiksa**, tidak ada yang dikecualikan. Itu terjadi selama Mac memakai VPN lain, exit node Tailscale, WARP untuk semua aplikasi, atau Mode ketat. Bila Cloudflare tidak menjawab, jawaban terakhir berlaku paling lama 1 jam.
- **Bila rumah Anda terlanjur diblokir**, tekan **Periksa sekarang**. Begitu alamatnya diketahui, blokirnya dibuka dan tercatat di Riwayat. Blokir yang Anda buat sendiri tidak pernah dibuka.
- **Aturan WAF lain tetap berlaku** untuk rumah Anda: serangan yang dikenali aturan, batas per pengunjung, dan daftar blokir.
- Sebagian penyedia internet memakai satu alamat IPv4 untuk banyak pelanggan. Bila begitu, pelanggan lain di alamat itu juga tidak diblokir otomatis. Matikan sakelarnya bila Anda tidak menginginkan itu; alamat yang tersimpan ikut dihapus.
- Lewat IPv6, Mac ini mengenali jaringan rumahnya sendiri tanpa bertanya, dan jaringan itu tidak pernah diblokir otomatis.

### Daftar alamat jahat
Sebagian alamat sudah dikenal dipakai untuk kejahatan sebelum mendatangi situs Anda. Kartu **Daftar alamat jahat** di **WAF > Daftar blokir** menolak alamat itu di semua situs, apa pun pilihan di **Per situs**. Awalnya mati, dan langsung memblokir begitu dinyalakan.

| Sumber | Isinya | Kemungkinan salah blokir |
|---|---|---|
| **Spamhaus DROP** | Jaringan yang dibajak atau disewa untuk spam dan kejahatan | Kecil |
| **CINS Army** | Alamat yang baru-baru ini terlihat menyerang jaringan lain | Lebih besar, misalnya bila alamat rumahan sudah berganti pemakai |

- Pilih satu atau keduanya. Menyalakan sebuah sumber berarti Anda menyetujui syaratnya; tautannya ada di kartu itu.
- **Yang tidak pernah ditolak**: alamat internet rumah Anda yang dikenal panel, Tailscale, dan alamat yang Anda pilih **selalu diizinkan**.
- **Bila pengunjung yang Anda kenal ikut ditolak**, tekan **Selalu izinkan** di **Pengunjung terbaru** atau **Kejadian terbaru**.
- Mac mengunduh daftarnya sekali sehari. **Perbarui sekarang** bisa dipakai paling cepat 1 jam sesudah unduhan terakhir, sesuai syarat sumbernya.
- Bila unduhan gagal, daftar yang lama tetap dipakai. Lonceng Peringatan memberi tahu sesudah 2 hari, dan sesudah 7 hari daftarnya berhenti dipakai sampai bisa diunduh lagi.
- **Alamat pengunjung tidak dikirim ke mana pun.** Pencocokannya terjadi di Mac ini. Sumbernya hanya melihat alamat internet Mac ini saat mengunduh.
- Daftar ini tidak menangkap penyerang yang memakai internet rumahan atau alamat yang belum dikenal.

### Sedang diserang
Untuk satu situs yang sedang dibanjiri permintaan. Situsnya tetap terbuka, tetapi browser pengunjung diperiksa dulu. Nyalakan di tab **Publik** situsnya, kartu **Sedang diserang**, lalu pilih lamanya: 1 jam, 6 jam, 24 jam, atau sampai Anda matikan. Yang berbatas waktu mati sendiri.

Selama menyala:

- **Pengunjung** dari internet melihat halaman pemeriksa sebentar, lalu situsnya terbuka sendiri. Yang sudah lolos tidak diperiksa lagi selama 6 jam, kecuali alamat internetnya berganti. Pengunjung yang mematikan JavaScript tidak bisa masuk.
- **API dan webhook** ikut tertahan, karena program tidak bisa melewati halaman itu. Masukkan alamatnya ke **Alamat yang dikecualikan**, misalnya `/api` atau `/webhook`. Alamat itu mencakup semua di bawahnya, dan bisa diisi sebelum modenya dinyalakan.
- **Kecepatan tiap pengunjung dibatasi**: 20 permintaan per detik sesudah lolos, dan 5 per detik di alamat yang dikecualikan. Yang melewatinya mendapat 429.
- **Mesin pencari** tidak bisa membaca situsnya. Karena itu panel mengingatkan bila mode ini menyala lebih dari 24 jam tanpa batas waktu.
- Alamat `.lab` dan Tailscale tidak diperiksa.

Kartu itu menampilkan berapa kali pemeriksaan dilewati dan kira-kira berapa permintaan yang ditahan. Yang ditahan tidak dihitung sebagai kunjungan di Analitik.

Bila halaman pemeriksa tidak jalan, situs tetap terbuka dan hanya pembatas kecepatan yang bekerja, 5 permintaan per detik. Panel mencoba menyalakannya lagi dan memberi tahu lewat lonceng Peringatan.

**Batasnya:**

- Penyerang yang memakai browser sungguhan tetap bisa lolos. Kecepatannya saja yang dibatasi.
- Permintaannya tetap sampai ke Mac lewat internet rumah Anda. Bila sambungannya sendiri yang penuh, pakai **Mode darurat**. Untuk domain sendiri di Cloudflare, mode **Under Attack** di dasbor Cloudflare menahannya sebelum sampai ke rumah.

### Mode darurat
Bila **Sedang diserang** tidak cukup, atau semua situs Anda terganggu, buka **WAF > Ringkasan**. Kartu **Mode darurat** menutup semua alamat publik sekaligus, dalam dua tingkat. Alamat `.lab` dan Tailscale tetap terbuka di keduanya.

1. **Tampilkan halaman perawatan**: pengunjung dari internet melihat halaman "sedang dalam perawatan" di semua situs. Layanan luar yang memanggil situs Anda, misalnya webhook pembayaran, ikut ditolak.
2. **Putuskan total**: muncul sesudah tingkat pertama, untuk saat Mac masih kewalahan. Semua alamat publik terputus, jadi tidak ada permintaan dari internet yang sampai ke Mac. Pengunjung melihat galat dari Cloudflare, dan webhook GitHub ikut berhenti.

**Buka lagi** mengembalikan semuanya:

| Jenis alamat | Sesudah diputus lalu dibuka lagi |
|---|---|
| Alamat tetap | Kembali di alamat yang sama |
| Alamat sementara tanpa batas waktu | Terbuka lagi dengan alamat baru |
| Alamat sementara berbatas waktu | Tidak terbuka lagi sendiri. Buka di tab **Publik** situsnya |

Keadaan ini bertahan sampai Anda membukanya lagi, juga bila Mac dimulai ulang. Selama menyala, lonceng Peringatan mengingatkan.

### Riwayat penjagaan
Tab **Riwayat** mencatat siapa yang diblokir otomatis dan siapa yang mengubah sesuatu: mode darurat, Sedang diserang, Daftar alamat jahat, situs yang dibuka atau ditutup, aturan WAF, dan daftar blokir. **Rincian** menampilkan permintaan yang membuat sebuah alamat diblokir. Lama simpannya mengikuti catatan alamat IP di **Analitik**. Alamat pengunjung tidak dikirim keluar dari Mac ini.

### Uji penjagaan
Di tab **Per situs**, tekan **Uji**. Mac ini mengirim satu contoh tiap serangan ke situsnya sendiri, lalu menampilkan mana yang ditolak, hanya dicatat, atau lolos. Contohnya tidak berbahaya, tidak sampai ke aplikasi, dan tidak masuk statistik. Bila hanya dicatat, tombol **Ubah ke Blokir** ada di situ juga.

### Batas WAF
Aturan di **Per situs** hanya melihat alamat halaman dan nama browser, dan isi formulir hanya diperiksa di alamat publik. WAF menahan bot dan serangan sembarangan, bukan pengganti aplikasi yang aman.

## Log aktivitas
Menu **Aktivitas** mencatat setiap aksi: siapa, apa, kapan, dari IP mana. Catatan saling terkait secara kriptografis sehingga perubahan atau penghapusan diam-diam dapat terdeteksi.

### Penyimpanan riwayat
Riwayat panel **tidak menumpuk tanpa batas**: panel memangkasnya sendiri kira-kira tiap dua jam. Kartu **Penyimpanan riwayat** di bagian bawah halaman Aktivitas menunjukkan ukuran database panel, serta jumlah catatan, tanggal tertua, dan masa simpan tiap jenis (jejak audit, riwayat pekerjaan, metrik sistem, metrik jaringan, kualitas koneksi, pembacaan perangkat keras).

- **Jejak audit** disimpan 365 hari dan **riwayat pekerjaan** 90 hari secara bawaan; keduanya selalu menyisakan catatan terbaru (minimal 1000 dan 200 baris) supaya tidak kosong. Metrik jaringan dan perangkat keras tetap 7 hari dan tidak bisa diubah.
- Admin bisa mengubah masa simpan audit (**90 sampai 3650 hari**; batas bawah menjaga jejak keamanan) dan riwayat pekerjaan (**7 sampai 3650 hari**). Nilai yang rusak atau di luar batas kembali ke bawaan, tidak pernah ke nilai yang menghapus lebih banyak.
- Memperpendek masa simpan baru berlaku pada pemangkasan berikutnya. Opsi **Hapus sekarang** memangkas seketika dan meminta konfirmasi ketik ulang karena penghapusannya permanen. Pekerjaan yang masih berjalan atau antre tidak pernah dihapus. Perubahan butuh verifikasi ulang dan tercatat di Aktivitas (`retention_set`).
- **Menghapus riwayat pekerjaan** (hanya admin): ikon tempat sampah di tiap baris menghapus satu riwayat beserta keluarannya. **Hapus yang gagal** (gagal, waktu habis, terputus, atau sebagian berhasil) dan **Hapus semua yang selesai** menghapus sekaligus sesudah Anda mengetik `hapus`. Pekerjaan yang antre atau berjalan tidak bisa dihapus.
- **Memangkas log audit** (hanya admin): catatan audit tidak bisa dihapus satu per satu, karena tiap catatan terkunci ke catatan sebelumnya dengan hash. Bagian pemangkasan di bawah tabel Audit membuang semua catatan sebelum tanggal yang dipilih, selalu dari ujung terlama, sehingga rantai hash tetap bisa diverifikasi. Catatan terbaru selalu dipertahankan.
- Keduanya meminta verifikasi ulang dan tercatat di Aktivitas.
- Berkas log aplikasi (nginx, database, dsb.) dikelola terpisah oleh `logrotate` harian di luar panel, bukan oleh kartu ini. Hanya log MacPanel dan layanan yang dikelolanya; log program lain tidak disentuh.

### Pekerjaan di latar belakang dan riwayat
Aksi yang lama (pasang atau hapus aplikasi Docker, pasang PHP atau runtime, backup, pembaruan, ganti versi database, deploy) berjalan di latar belakang, bukan di tab browser. Menutup atau memuat ulang halaman **tidak membatalkannya**.

- **Tombol Pekerjaan** di bilah atas menampilkan jumlah pekerjaan yang antre atau berjalan. Klik membuka **Pekerjaan dan riwayat** dengan tab **Semua, Berjalan, Antre, Selesai, Gagal, Waktu habis** beserta jumlahnya (status Terputus dan Sebagian berhasil ikut tab Gagal). Klik sebuah baris untuk membuka rinciannya. Daftarnya memuat 50 pekerjaan terbaru ditambah semua yang masih aktif; **Semua aktivitas** membuka riwayat lengkap dengan pencarian.
- **Baki pekerjaan** (pojok kanan bawah) menampilkan tiap pekerjaan yang antre atau berjalan: nama dalam kalimat biasa, lama berjalan, dan baris keluaran terbaru (mis. unduhan layer image). Setelah halaman dimuat ulang atau dibuka dari perangkat lain, baki memuat ulang pekerjaan yang masih berjalan. Yang sukses hilang sendiri; yang gagal tetap tampil sampai Anda menutupnya.
- **Antre**: pekerjaan panjang dijalankan satu per satu. Yang kedua berstatus **Antre** (dengan penjelasan) sampai yang pertama selesai, lalu berubah menjadi **Berjalan**. Aksi cepat, misalnya menjeda situs, hanya menunggu 20 detik. Sesudah itu panel menjawab bahwa tidak ada yang diubah; ulangi setelah pekerjaannya selesai.
- **Aktivitas > Pekerjaan dan riwayat** adalah tabel semua pekerjaan: waktu, nama, pengguna, status, dan durasi. Tombol **Detail** membuka keluaran lengkap, lama menunggu antrean, kode keluar, dan tombol salin; untuk pekerjaan yang masih berjalan, keluarannya diperbarui langsung. Pintasan di atas tabel menyaring menurut status.
- **Terputus**: bila panel dimulai ulang saat sebuah pekerjaan berjalan (mis. saat panel diperbarui), pekerjaan itu terpotong dan ditandai Terputus. Jalankan aksinya lagi; pemasangan aman diulang.
- Keluaran pekerjaan disamarkan dari kata sandi dan token, serta log unduhan image dipadatkan (satu baris per layer) supaya riwayat tidak membengkak.

## Model keamanan singkat
- Panel hanya mendengarkan loopback dan hanya terbuka lewat nginx untuk jaringan privat.
- Panel tidak berjalan sebagai root dan tidak memakai shell untuk perintahnya; ia hanya memanggil perintah `macpanel` yang tetap dengan argumen yang divalidasi. Tugas bertipe Shell di Worker dan cron adalah pengecualian: isinya skrip Anda sendiri.
- Fitur yang butuh `sudo` meminta kata sandi login Mac, memakainya sekali lewat stdin, dan tidak menyimpannya. Setelah 5 kata sandi salah dalam 10 menit, percobaan ditolak sementara.
- Bagian MacPanel yang berjalan sebagai root hanya yang Anda pasang sendiri: pengelola blokir port, layanan proxy untuk semua aplikasi, dan `dnsmasq` (untuk DNS `.lab`) yang sudah dikunci di **Sistem > DNS**. `tailscaled` dari Homebrew, dan `dnsmasq` selama belum dikunci, juga berjalan sebagai root, padahal berkasnya bisa diubah akun Anda. Batasnya ditulis di `SECURITY.md`.
- Situs yang dibuka ke internet berjalan terisolasi, kecuali Anda mematikannya: bila dibobol, kodenya tidak bisa membaca berkas lain di Mac ini. Caranya dan batasnya ada di bab Website, "Isolasi situs".
- Tidak ada terminal web maupun pengelola berkas.
- Kata sandi database tidak pernah dikirim ke layar kecuali Anda meminta lewat aksi yang diverifikasi.

## Pencarian cepat

Kotak **Cari** di bilah atas membuka pencarian untuk halaman dan tab (mis. "tailscale", "bersihkan cache", "crontab"), situs, layanan, database, tugas, dan judul dokumen. Pintasan: `Ctrl K` (atau `Cmd K` di Mac) dari mana saja, atau `/` bila tidak sedang mengetik. Panah memilih, Enter membuka, Esc menutup. Data situs dan layanan dimuat saat pencarian dibuka dan disimpan sebentar; halaman khusus admin tidak muncul untuk peran hanya-baca.

## Bahasa

Panel tersedia dalam Bahasa Indonesia dan English. Pilih bahasa dari menu profil (pojok kanan atas), halaman Profil saya, atau layar login. Pilihan disimpan di akun Anda sehingga ikut ke perangkat lain; di layar login hanya diingat di browser ini.

Urutan penentuan: pilihan akun, lalu bahasa browser, lalu Indonesia. Antarmuka, panduan ini, tanggal dan jam, peringatan perangkat keras/jaringan/paparan layanan, katalog pembersihan disk, judul pekerjaan, dan pesan galat mengikuti bahasa pilihan. Log pekerjaan diterjemahkan baris demi baris saat ditampilkan; baris dari alat lain (brew, npm, Docker) tampil apa adanya, dan tombol salin menyalin keluaran aslinya. Bahasa pesan ke ponsel dipilih sendiri di **Pengaturan > Notifikasi ponsel**. Teks yang belum punya terjemahan tampil dalam bahasa Indonesia.

Cara menambah bahasa ada di `CONTRIBUTING.md` pada repo MacPanel.

# Perintah macpanel

`macpanel` adalah perintah di Terminal yang dipakai panel di belakang layar. Anda juga dapat memakainya langsung. Semua perintah menolak argumen yang tidak valid, dan aman diulang.

`lab` adalah nama lama dari perintah yang sama, dan berhenti di versi 1.13.0: ia tidak menjalankan apa pun, hanya menyebut nama barunya, dengan kode keluar 1. Ganti `lab` dengan `macpanel` di skrip Anda; perintah di belakangnya tetap sama. Worker dan cron yang masih memanggil `lab` gagal sejak versi itu. Namanya ada di Ringkasan dan di halaman **Worker dan cron**, lengkap dengan barisnya, dan di Terminal lewat `macpanel setup old-name`; isinya tidak pernah diubah sendiri. Bila `lab` di Mac Anda milik program lain, MacPanel tidak menyentuhnya.

## Perintah pendek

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
- Versi: `macpanel --version` menyebut versi kode di `~/MacPanel/server/panel`, dan `~/MacPanel/server/panel/panel version` versi program panelnya. Keduanya berbeda bila kode baru sudah diambil tetapi belum dipasang.
- Kode keluar: 0 berhasil, 1 gagal, 2 argumen salah, 3 sebagian berhasil (misalnya hanya sebagian paket yang diperbarui, atau ada database yang tidak ikut backup). Kode lain juga berarti gagal, dan pesannya menyebut sebabnya.
- Yang dibahas di bab lain: `macpanel proxy` di bab Aplikasi dan layanan; `macpanel warp`, `macpanel egress`, `macpanel tun`, `macpanel webrtc`, dan `macpanel doh` di bab Proxy dan Cloudflare WARP.
- Sebagian perintah di `--help` dipanggil LaunchAgent atau perintah lain dan tidak untuk dipakai langsung, misalnya `guard`, `tick`, `serve`, dan `macpanel apache site-add`.

## Uninstall

`macpanel uninstall` melepas MacPanel dan, bila diminta, aplikasi bundelnya. Tanpa `--apply` hanya mencetak rencana dan tidak mengubah apa pun, jadi selalu lihat rencananya dulu.

```
macpanel uninstall --level 1                      # rencana: panel saja
macpanel uninstall --level 2                      # rencana: + aplikasi dihentikan (paket dan data tetap)
macpanel uninstall --level 3 --backup-dir ~/Backups-macpanel   # rencana: semuanya
macpanel uninstall --level 1 --apply              # jalankan
```

- Rencana mencetak persis apa yang dilepas, lalu daftar "Tetap ada setelah tingkat ini". Tambahkan `--lang en` untuk mencetak rencana, pertanyaan, dan galatnya dalam bahasa Inggris; panel menambahkannya sendiri bila bahasanya Inggris.
- Jalankan sebagai pengguna biasa; `sudo` dipanggil per langkah dan meminta kata sandi Anda. Panel hanya menampilkan perintahnya (bagian bawah Pengaturan) dan tidak menjalankannya.
- Pelepasan ditolak selama ada perubahan firewall yang menunggu dipertahankan.
- Bila mode semua aplikasi (TUN) terpasang, langkah pertama di tingkat 1 sampai 3 Anda jalankan sendiri: `sudo /bin/bash /Library/MacPanelTun/remove.sh`. Selama `/Library/MacPanelTun` masih ada, tidak ada yang dilepas, supaya Mac tidak kehilangan internet.
- Tingkat 1 sampai 3 tidak pernah menyentuh Tailscale (lihat tingkat 4 dan `macpanel tailscale` di bawah), Homebrew sendiri, dan toolchain (mise, go, node, composer).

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

`macpanel firewall` memakai firewall bawaan macOS (pf) untuk menolak sambungan masuk ke satu port dari perangkat lain di LAN. Layanannya tetap berjalan; yang ditutup hanya jalur masuknya.

```
macpanel firewall block 8080 --dry-run   # lihat langkahnya, tanpa mengubah apa pun
macpanel firewall block 8080             # tutup (loopback dan Tailscale tetap boleh)
macpanel firewall block 8080 --allow none  # tutup, hanya loopback yang boleh
macpanel firewall status                 # daftar port yang diblokir dan mana yang aktif di kernel
macpanel firewall verify                 # bukti aturan benar-benar aktif di kernel
macpanel firewall unblock 8080           # buka kembali
macpanel firewall install                # pasang helper SEKALI (sudo); sesudahnya tanpa sudo
macpanel firewall block 3000 --allow none --revert-after 60   # batalkan otomatis dalam 60 detik kecuali dikonfirmasi
macpanel firewall confirm                # tahan perubahan yang menunggu pengembalian otomatis
```

- **Pemasangan sekali**: `macpanel firewall install` meminta kata sandi `sudo` satu kali di Terminal Anda, lalu memasang helper kecil milik root. Sesudah itu `block`, `unblock`, dan tombol di panel tidak lagi butuh `sudo`. Dari panel, isi kata sandi login Mac di kartu firewall: panel meneruskannya lewat stdin ke perintah yang sama (hanya perintah itu), tanpa menyimpan atau mencatatnya; percobaan salah dibatasi 5 kali per 10 menit. Bila kartu itu menyebut versi helpernya lebih lama dari panel, pasang ulang dengan cara yang sama; aturan yang ada tetap dipakai.
- **Mencopot helper**: `macpanel firewall uninstall` (atau **Hapus helper dan semua aturan** di kartu yang sama) menghapus helper dan semua aturan tanpa `sudo`, jadi port yang diblokir terbuka lagi. Tanpa helper, `block` dan `unblock` tetap bisa dipakai di Terminal dan meminta `sudo` di tiap langkah.
- **Batas helper**: hanya mengubah daftar port (blokir dari LAN atau blokir total), tidak menerima perintah lain, dan hanya menjawab pengguna yang memasangnya. Panel sendiri tidak memegang hak root.
- **Perlindungan**: port 22 (SSH) tidak bisa diblokir. Port penting (53, 80, 443, 9100, 9101, 41641) hanya boleh diblokir dari LAN, bukan total. Blokir total lewat panel otomatis dibatalkan setelah 60 detik kecuali dikonfirmasi, supaya Anda tidak terkunci.
- Aturan dimuat ulang otomatis saat boot oleh LaunchDaemon. Saat boot, port ditutup lebih dulu lalu **menunggu Tailscale tanpa batas waktu**; begitu Tailscale siap, izin Tailscale dipasang otomatis. Perubahan daftar port langsung dimuat tanpa memulai ulang Mac.
- Konfigurasi pf yang ada dicadangkan (`.bak.<waktu>`) dan sintaks aturan diuji sebelum diganti.
- Menguji dari Mac ini lewat IP LAN tidak membuktikan port tertutup (sambungan lokal lewat loopback). Ujilah dari perangkat lain di jaringan yang sama.

## Website
```
macpanel site add <nama> <folder|port> [--php 8.4] [--wordpress] [--apache] [--build]
macpanel site new <nama> [--php 8.4] [--apache]   # folder baru berisi halaman contoh
macpanel site clone <nama> <url> [--branch main] [--php 8.4|none]   # dari repositori git
macpanel site folders                             # folder di wwwroot yang belum menjadi situs (JSON)
macpanel site list | remove <nama> [--delete-folder [--permanent]]
macpanel site replaced list                       # folder yang pernah dihapus bersama situsnya
macpanel site replaced restore|purge <id>         # kembalikan / hapus permanen
macpanel site enable|disable <nama>               # aktifkan / jeda
macpanel site cert <nama>                         # terbitkan ulang sertifikat
macpanel preview list [<situs>]                   # salinan uji per cabang Git
macpanel preview branches|check <situs>           # cabang di repositorinya / bisa tidaknya dibuat salinan
macpanel preview create <situs> --branch <cabang> --data copy|empty [--uploads]
macpanel preview update|refill|keep|remove <salinan>
macpanel preview net <salinan> --for 1h|8h|always|off   # sambungan keluar
macpanel preview settings <situs> [--auto on|off] [--steps a,b]
macpanel siteclone <asal> <tujuan> [--with-db]   # kunci email, pembayaran, dan layanan luar lain dikosongkan di .env salinan
macpanel appinstall laravel|wordpress <nama> [--php 8.4] [--db mariadb|mysql]
macpanel appinstall go|python|nextjs <nama> [--runtime <versi>] [--port <port>]
macpanel deploy info <nama>                       # langkah deploy yang tersedia untuk situs ini
macpanel deploy run <nama> <langkah,langkah>
macpanel deploy history <nama>                    # deploy sebelumnya; <- berarti masih bisa dibatalkan
macpanel deploy rollback <nama> <id>              # kode dan hasil build kembali ke sebelum deploy itu
macpanel deploy restore-db <nama> <id>            # database kembali ke isi sebelum migrasinya
macpanel deploy key [--create] [--site <nama>]    # kunci publik untuk ditempel di repositori privat
macpanel deploy host <host> [--accept SHA256:...] # sidik jari server git: lihat, lalu terima
macpanel deploy use-key <nama> deploy|account     # kunci yang dipakai git pull situs ini
macpanel laravel status <nama>                    # langkah penyiapan yang sudah dan belum (JSON)
macpanel laravel setup <nama> [--db mariadb|mysql|pgsql]
```

### WAF, halaman galat, dan mode perawatan
```
macpanel pages status [<situs>]
macpanel pages maintenance <situs> on|off [--note "Kembali pukul 10:00"]
macpanel pages set <situs> 403|404|502|503 < halaman.html   # halaman galat buatan sendiri
macpanel pages show|reset <situs> 404              # tampilkan / kembali ke bawaan
macpanel waf status [--json]                       # aturan tiap situs dan daftar blokir
macpanel waf install                               # pasang, atau perbarui setelah ada situs yang belum dijaga
macpanel waf site <nama> --mode log|block|off [--rate 10] [--login on|off]
macpanel waf ip block|allow|remove <ip atau rentang> [--site <nama>] [--note "..."]
macpanel waf rule add|remove ua|path|country --value <isi> [--only] [--site <nama>] [--note "..."]
macpanel waf auto set [--on|--off] [--limit 10|20|50]   # blokir otomatis; --off juga membuka semua yang sedang diblokirnya
macpanel waf auto set --home on|off                # jangan blokir internet rumah ini; off juga menghapus alamat yang tersimpan
macpanel waf auto look                             # tanyakan alamat internet rumah ini ke Cloudflare sekarang
macpanel waf auto release <ip>                     # buka satu blokir otomatis
macpanel waf test <situs> --json                   # kirim contoh serangan yang tidak berbahaya ke situs sendiri
macpanel waf lists status [--json]                 # Daftar alamat jahat: sumber, jumlah, dan kapan diperbarui
macpanel waf lists set [--on|--off] [--sources spamhaus,cins]
macpanel waf lists update                          # paling cepat 1 jam sesudah unduhan terakhir
macpanel waf body status [--json]                  # pemeriksaan isi formulir: berjalan atau tidak, dan pilihan tiap situs
macpanel waf body set <situs> off|log|block
macpanel waf body found [--json] [--limit N] [<situs>]   # yang ditemukan, terbaru dulu
macpanel waf body allow|revoke <situs> --page <halaman> [--rule <nomor>] [--field <kolom>]   # tanpa --rule: seluruh isi halaman itu
```
`--mode` hanya mengatur permintaan yang mirip serangan; daftar blokir selalu berlaku. Tanpa `--site`, sebuah keputusan berlaku di semua situs, dan `remove` hanya mengeluarkan yang untuk semua situs. Keputusan dengan `--site` menang di situs itu dan dikeluarkan dengan `--site` yang sama.

### Apache (opsional, untuk `.htaccess`)

nginx tetap menjadi pintu depan (HTTPS dan pembatasan Tailscale). Situs bertipe Apache dilayani Apache di `127.0.0.1:8080`, yang tidak bisa dijangkau dari jaringan.

```
macpanel app install httpd              # pasang Apache dari Homebrew (belum menyala)
macpanel service start httpd            # nyalakan (stop | restart juga ada)
macpanel site add blog ~/MacPanel/wwwroot/blog --apache [--php 8.4]
macpanel apache sites                   # daftar vhost Apache
macpanel apache config                  # bangkitkan ulang config dan uji sintaks
```

Config Apache dibangkitkan oleh `macpanel` (jangan diedit tangan, akan ditimpa). `--apache` tidak digabung dengan `--wordpress` atau port proxy. Di panel: **Website > Tambah situs**, centang **Layani dengan Apache**.

## Akses publik
```
macpanel app install cloudflared        # pasang Cloudflare Tunnel (tanpa proses sendiri)
macpanel public on blog --ttl 120       # buka situs ke publik 120 menit (5-1440; 0 = tanpa batas), mencetak alamat acak
macpanel public on blog --no-isolate    # buka tanpa menyalakan isolasinya; berlaku juga untuk public fixed
macpanel public ttl blog 480            # ubah batas waktunya, dihitung dari sekarang (0 = tanpa batas); alamat tetap
macpanel public resume                  # nyalakan lagi akses tanpa batas setelah Mac dimulai ulang (panel menjalankannya sendiri)
macpanel public https blog on           # pengunjung http dialihkan ke https (bawaan); off = http juga diizinkan
macpanel public status [--json]         # tunnel aktif dan sisa waktunya
macpanel public off blog                # tutup satu situs (atau: macpanel public off --all)
macpanel public check blog --json       # yang perlu diperbaiki sebelum situs dibuka
macpanel public auth blog on            # minta kata sandi di alamat publik saja; butuh satu pengguna di tab Akses
macpanel public attack on blog --for 1h # Sedang diserang: 1h, 6h, 24h, atau manual (sampai dimatikan)
macpanel public attack off blog
macpanel public attack free blog --set /api,/webhook   # alamat yang dikecualikan; --set "" mengosongkan, tanpa --set menampilkan
macpanel public attack status           # situs mana yang menyala, dan sampai kapan
macpanel public emergency maint         # halaman perawatan di semua alamat publik
macpanel public emergency cut           # putuskan semua alamat publik
macpanel public emergency off           # buka lagi
macpanel public emergency status --json # tingkatnya, dan alamat yang terbuka
```
Listener loopback per situs dibuat di `nginx/public/public-NAMA.conf` (di luar `sites/`, jadi tidak tampil sebagai situs; `nginx.conf` ditambah satu baris include dengan cadangan) dan dihapus otomatis saat tunnel berhenti. Situs sistem, proxy ke layanan internal, dan situs Apache ditolak.

### Isolasi situs
```
macpanel isolate status [--json] [blog]  # situs mana yang terisolasi
macpanel isolate on blog [--trial]       # isolasi situs, worker, dan cronnya; --trial = 7 hari pertama hanya mencatat
macpanel isolate off blog                # matikan; izin yang sudah diberikan tetap disimpan
macpanel isolate denied blog             # yang ditolak
macpanel isolate allow blog read|write <folder>   # izinkan satu folder
macpanel isolate allow blog port 6379    # izinkan satu port di Mac ini
macpanel isolate revoke blog read|write|port <isi>  # cabut izinnya
```
Bila sesuatu tidak bisa berjalan terisolasi, `on` mengembalikan semuanya. Penjelasan dan batasnya ada di bab Website, "Isolasi situs".

## Database
```
macpanel db list
macpanel db sizes                                  # ukuran tiap database per mesin (JSON, byte)
macpanel db create <nama> [--engine mariadb|mysql|pgsql]
macpanel db dump <nama> [--engine ...]
macpanel db restore <nama> [--engine ...] [--file <dump>] [--events-off]   # hanya ke database yang kosong; --events-off: jadwal (EVENT) dibuat mati
macpanel db drop <nama> [--engine ...]
macpanel db creds <nama> [--engine ...]            # kredensial user proyek (mencetak kata sandinya)
macpanel db passwd <nama> [--engine ...] [--password-stdin]   # ganti kata sandi user proyek
macpanel db user list <db> [--engine ...]
macpanel db user add <db> <user> --privs ro|rw|all [--engine ...] [--password-stdin]
macpanel db user passwd|remove <db> <user> [--engine ...]
macpanel db user privs <db> <user> --privs ro|rw|all [--engine ...]
macpanel db root-passwd --engine mariadb|mysql|pgsql [--password-stdin]
macpanel db login mariadb|mysql|pgsql [--password-stdin]   # simpan kata sandi administrator yang diganti di luar panel; dicoba dulu, server tidak diubah
macpanel db slow mariadb|mysql|pgsql [--json]           # query paling lambat, nilainya disamarkan
macpanel db slow mariadb|mysql|pgsql on|off|clear [--yes]   # pencatatan; --yes bila perlu mulai ulang atau daftar dihapus
macpanel db slow pgsql grant --yes                      # jadikan akun panel administrator PostgreSQL, supaya daftarnya terbaca
macpanel db slow mysql clear-log --yes                  # hapus berkas log query lambat MySQL dan arsipnya
macpanel dbcfg get|set mariadb|mysql|redis ...
macpanel redis info | scan [pola] | get <kunci> | del <kunci> [--db N]
macpanel redis password status|enable|disable
```
Kata sandi pilihan sendiri dibaca dari stdin (`--password-stdin`), tidak pernah lewat argumen. Tanpa itu, kata sandi acak dibuat dan dicetak sekali; `db login` menanyakannya di Terminal. Bawaan `--engine` adalah `mariadb`. Port: MariaDB 3306, MySQL 3307, PostgreSQL 5432.

### Pindah versi mesin
```
macpanel db active [<mesin>] [bin|formula|version]   # versi aktif tiap mesin database
macpanel db versions <mesin>                       # versi tersedia dan terpasang (JSON)
macpanel db install <mesin> <versi>                # pasang formula tujuan saja, tanpa mengganti apa pun
macpanel db rehearse <mesin> <versi> [--json]      # latihan pada salinan data; data asli hanya dibaca
macpanel db upgrade <mesin> <versi> [--rehearse-only] [--yes]   # alur yang dipakai panel: pasang, latih, lalu ganti
macpanel db switch <mesin> <versi> [--dry-run] [--yes]   # hentikan penulisan, salin, verifikasi, tukar layanan; gagal = kembali otomatis
macpanel db recover [<mesin>] [--yes]              # diagnosis, atau pemulihan (--yes) bila pindah versi terhenti di tengah jalan
```

## Versi PHP CLI
```
macpanel php shims                       # pasang pemilih versi php (blok PATH di ~/.zshrc, dengan cadangan)
macpanel php default [8.3]               # tampilkan atau atur default global CLI
macpanel php which [folder]              # versi yang terpakai di folder dan alasannya
macpanel php status [--json]             # default, shim, dan versi web per situs
```

## Runtime (PHP, Node, Go, Python)
```
macpanel php list | install <ver> | remove <ver>
macpanel ext list <ver> | install|remove|enable|disable <ver> <nama>
macpanel ini get <ver> | set <ver> kunci=nilai
macpanel composer status | install | update | run <situs> <langkah>
macpanel runtime list | install | use | remove <alat> <versi>
```

## Domain lokal (`macpanel domain`)

```
macpanel domain status            # JSON: akhiran sekarang, situs, DNS, resolver, rujukan .env (hanya membaca)
macpanel domain check test        # JSON: penilaian akhiran dan rencana nama baru (hanya membaca)
macpanel domain set test --dry-run  # tampilkan rencana tanpa mengubah apa pun
macpanel domain set test          # ganti akhiran; nama lama tetap dilayani berdampingan (butuh sudo)
macpanel domain set mycompany --accept-risk   # akhiran di luar daftar saran, risiko disetujui
macpanel domain finish            # matikan nama lama setelah semua perangkat berpindah
macpanel domain rollback          # batalkan migrasi yang belum selesai; yang diubah selama transisi dipertahankan
```

Akhiran disimpan di `server/tld` (di bawah folder utama). Selama transisi nama lama ada di `server/tld-old`. Cadangan tiap langkah ada di `backup/domain-<waktu>-set|finish` (izin 0700). `set` mengubah nginx, sertifikat mkcert, konfigurasi dnsmasq, `/etc/resolver/<akhiran>`, dan origin panel; kegagalan di tengah jalan memulihkan semuanya. `sudo` hanya untuk dnsmasq dan `/etc/resolver`; dari panel, kata sandi dikirim lewat stdin.

## Berkas dnsmasq (`macpanel dns`)

```
macpanel dns status               # JSON: terkunci atau belum, apa yang dijawab, perlu diperbarui atau tidak (hanya membaca)
macpanel dns lock --dry-run       # tampilkan yang akan dijawab tanpa mengubah apa pun
macpanel dns lock                 # kunci, atau perbarui bila sudah terkunci (butuh sudo)
macpanel dns lock --tailnet       # jawab juga perangkat Tailscale; --local kembali ke Mac ini saja
macpanel dns unlock               # kembali ke layanan dan berkas Homebrew (butuh sudo)
macpanel dns script install       # cetak skrip yang dijalankan dengan sudo, tanpa menjalankannya
```

dnsmasq berjalan sebagai root. `macpanel dns lock` menyalin programnya dari Homebrew ke `/Library/MacPanelDNS`, menulis konfigurasinya sendiri dari akhiran, alamat, dan terusan yang sedang dipakai, lalu mengganti layanan Homebrew. Pada Mac baru ia juga menulis `/etc/resolver/<akhiran>`. Nama lokal, dan nama internet bila DNS terenkripsi menyala, tidak terjawab beberapa detik; bila jawabannya tidak kembali, semuanya dipulihkan. Bila konfigurasi Anda memuat pilihan yang tidak dikenal MacPanel, barisnya disebut dan tidak ada yang diubah.

Sesudah terkunci, menyunting berkas di folder Homebrew atau menjalankan `brew upgrade dnsmasq` tidak mengubah yang berjalan: jalankan `macpanel dns lock` lagi untuk memperbarui salinannya. Lakukan juga setelah alamat Tailscale Mac ini berubah. `macpanel domain` dan `macpanel doh` menulis lewat skrip yang sama dan tetap meminta kata sandi satu kali.

## Worker dan cron

Pengganti Supervisor dan crontab, dijalankan launchd (berjalan setelah Anda login di Mac).

```
macpanel worker add <nama> --type php|node|python|cmd --dir <folder> --cmd "<perintah>" [--php 8.4] [--procs 2] [--env KUNCI=nilai]
macpanel worker add <nama> --type shell --dir <folder> --script-stdin     # isi skrip dibaca dari stdin
macpanel job add <nama> ... <salah satu jadwal>
macpanel job add <nama> --type url --url https://situs.lab/schedule/run --cron @hourly
macpanel worker|job list | status | restart | remove | logs
macpanel worker|job runs <nama> [--json]                                 # riwayat: kapan jalan, berapa lama, dan hasilnya
macpanel worker|job disable | enable <nama>                              # jeda (tetap mati sesudah Mac dimulai ulang) | nyalakan lagi, juga hasil pemulihan
macpanel worker|job edit <nama> [pilihan yang sama dengan add]           # hanya yang disebut yang berubah; versi lama kembali bila yang baru gagal
macpanel worker|job show <nama>                                          # isi tugas (JSON); dari variabel lingkungan hanya namanya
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

Zona waktu mengikuti Mac. Daftar `macpanel job list` memisahkan jadwal dan perintah dengan tab.

**Saran untuk proyek Laravel**

```
macpanel laravel queue show|retry|forget <situs> [id ...]   # job gagal dan error terakhir (JSON) | antrekan lagi | hapus dari daftar; tanpa id = semua
macpanel laravel detect      # JSON: proyek Laravel di nginx dan saran scheduler/worker (hanya membaca)
```

Di menu **Worker dan cron**, kartu **Proyek Laravel** memakai hasil perintah ini. Proyek dikenali dari situs nginx yang `root`-nya folder `public/` di bawah `~/MacPanel/wwwroot` dan punya `artisan`. Saran dibuat dari isi proyek, bukan tebakan:

| Bagian | Disarankan bila | Tidak perlu bila |
|---|---|---|
| Scheduler (cron `php artisan schedule:run` tiap menit) | Kode punya tugas terjadwal (`$schedule->command(...)` di `app/Console/Kernel.php` atau `Schedule::command(...)` di `routes/console.php`; baris yang dikomentari tidak dihitung) dan belum ada cron job-nya | Tidak ada tugas terjadwal |
| Worker queue (`php artisan queue:work`, atau `horizon` bila `laravel/horizon` terpasang) | `QUEUE_CONNECTION` bukan `sync`/`null` **dan** ada kode yang mengirim job (`ShouldQueue`, `dispatch`) | `QUEUE_CONNECTION=sync` (job jalan langsung di request), atau tidak ada kode yang mengirim job |

Bila kode mengirim job tetapi `.env` tidak punya `QUEUE_CONNECTION`, statusnya **Periksa**. Dari `.env` hanya nilai `QUEUE_CONNECTION` yang dibaca. Tombol **Buat scheduler** / **Buat worker** membuka dialog yang menampilkan nama, folder, perintah, dan jadwal sebelum dibuat (memakai `macpanel job add` / `macpanel worker add` yang sama); **Buat manual** tersedia juga untuk yang tidak disarankan. Tidak ada yang dibuat otomatis.

## Docker
```
macpanel docker status|overview|stats
macpanel docker container start|stop|restart|remove|logs <nama>
macpanel docker image pull|remove <ref> | prune
macpanel docker compose list | up|down|ps|logs <proyek>
macpanel docker app list                           # katalog aplikasi dan statusnya (JSON)
macpanel docker app versions <id>                  # versi yang bisa dipilih
macpanel docker app inspect <id>                   # tinjau image, port, volume, nama variabel .env sebelum memasang
macpanel docker app install <id> --ref <versi> [--accept-unverified]   # bendera wajib untuk aplikasi dari sumber luar
macpanel docker app remove <id> [--delete-data --yes]   # data disimpan kecuali --delete-data
macpanel docker app source list|add <url>|sync <id>|remove <id>   # sumber katalog tambahan dari repo Git
macpanel docker location status|move <internal|/Volumes/nama>|forget-backup   # lokasi data Docker; lokasi lama jadi cadangan
macpanel service autostart docker on|off|status    # naik sendiri saat login; tidak menyalakan atau mematikan sekarang
```

## Layanan dan aplikasi
```
macpanel service list
macpanel service start|stop|restart|logs <nama>   # stop: tetap mati juga setelah Mac dimulai ulang; restart tidak menyalakan yang di-stop
macpanel app list                                 # aplikasi opsional dan statusnya
macpanel app install|remove <nama>
macpanel nginx test | reload
```

## Pasang ulang dan pulihkan
```
macpanel setup check [--json]                     # periksa tiap bagian; kode keluar 1 bila panel tidak bisa dipakai
macpanel setup agents | certs | workers           # jadwal backup dan rotasi log | sertifikat yang hilang | worker yang disimpan uninstall tingkat 2
macpanel setup upgrade                            # terapkan perubahan rilis di luar panel (nginx, jadwal); aman diulang, dijalankan sendiri oleh ./install.sh
macpanel setup old-name                           # worker dan cron yang masih memakai nama lama; hanya membaca
macpanel setup plan mariadb|mysql|pgsql|redis|mise [--json]   # sebelum memasang: besar unduhan, ruang, port, dan yang menghalangi; hanya membaca
macpanel setup db mariadb|mysql|pgsql             # pasang satu database di loopback; data yang ada tidak ditimpa, dan mengulang yang gagal melanjutkannya
macpanel setup redis | mise                       # pasang Redis dan jalankan di loopback | pasang mise (versi Node, Go, Python, pnpm)
macpanel setup stack [--php 8.4,8.5] [--db ...] [--yes]   # PHP, database, Redis, Composer, runtime; tanpa --yes hanya rencana
macpanel restore plan [backup] [--json]           # bandingkan backup dengan Mac ini (hanya baca)
macpanel restore packages [backup] [--casks] [--yes]      # pasang paket dari manifest
macpanel restore db <mesin> [backup] [--yes]      # muat dump, hanya ke mesin yang masih kosong
macpanel restore list | check | show [backup]     # backup di semua disk | periksa keutuhan dan baca isinya | isi dan hasil (JSON)
macpanel restore apply [backup] --sites ... --dbs ... --tasks ... [--key-stdin] [--no-build] [--yes]   # pulihkan yang dipilih; tanpa --yes hanya rencana
macpanel restore apply [backup] --sites toko --dbs mariadb:toko --replace toko,mariadb:toko --yes      # ganti yang sudah ada; versi sekarang disimpan dulu
macpanel restore drill [backup] [--every N]       # uji pulih ke tempat sementara; --every: jarak uji otomatis dalam hari, 0 = mati
macpanel restore undo | forget <id>               # tukar kembali dengan versi yang disimpan | hapus versi itu (id dari `macpanel restore list`)
```
Tambahkan `--lang en` untuk keluaran bahasa Inggris. Langkah lengkapnya ada di bab Pasang ulang.

## Backup dan pembaruan
```
macpanel backup run | list | prune | delete | ls | extract
macpanel backup config get|set                    # jadwal dan retensi
macpanel backup extras info|db|restore [--days N] [--dry-run]   # dump dan hasil ekstrak lama: ukurannya, atau hapus yang lebih tua dari N hari
macpanel backup loc list|set|move|forget           # lokasi backup tunggal (internal atau /Volumes/<disk>), pindahkan backup lama
macpanel backup folders list|add|remove [folder]   # folder tambahan di setiap backup, mis. ~/Documents/kerja
macpanel repos list|scan|mute|unmute              # repo git dengan commit atau perubahan yang belum terkirim (tanpa jaringan)
macpanel backup dest status|set|clear|install-age  # tujuan offsite (--dir /Volumes/<disk>/...), kunci publik age (--age-recipient age1..., kosong = matikan), dan memasang age
macpanel audit list|scan|auto on|off              # celah yang sudah diumumkan di paket composer, npm, dan pnpm proyek; scan butuh internet
macpanel audit mute|unmute <proyek>               # berhenti atau mulai lagi mengingatkan satu proyek
macpanel support list                             # sampai kapan versi yang terpasang mendapat perbaikan keamanan (tanpa jaringan)
macpanel update check [--json]                    # dikelompokkan: runtime, layanan, aplikasi, alat, pustaka, panel
macpanel update plan <target> [--json]            # rencana (hanya baca): diminta, dependent yang ikut naik, pin dilepas sementara, layanan di-restart, yang dilewati
macpanel update apply <paket> [--allow-pinned] [--allow-major] [--no-backup] [--dry-run]   # target: formula, mise:<alat>, npm:<aplikasi>, docker:<id>, lib:all; --allow-major untuk npm dan Docker (data disalin), alat CLI, dan pustaka yang dilewati hanya karena mayor; kode keluar 3 = sebagian berhasil
macpanel update auto status|preview [--json]      # pembaruan otomatis: keadaan, atau penilaian aman/tidak tiap pembaruan sekarang (hanya baca)
macpanel update auto on|off|set [--mode install|notify] [--every weekly|daily] [--day sun..sat] [--time JJ:MM]   # bawaan mati; on memasang LaunchAgent, off menghapusnya
macpanel update auto ack                          # lanjutkan setelah kegagalan
macpanel update inventory [--json]                # semua paket Homebrew terpasang: jenis, pin, dipakai oleh, usang, boleh dihapus/alasan terkunci (hanya baca)
macpanel pkg remove <nama> [--cask] [--json]      # rencana hapus satu alat CLI atau aplikasi Mac: ukuran, pustaka yatim, baris Brewfile (hanya baca)
macpanel pkg remove <nama> [--cask] --yes         # jalankan: cek diulang, brew uninstall tanpa --force/--zap, lalu baris Brewfile dihapus (cadangan .bak-<waktu>)
macpanel pkg autoremove [--json]                  # pratinjau pustaka tak terpakai (brew autoremove --dry-run) beserta ukuran
macpanel pkg autoremove --yes --expect <kode>     # jalankan; ditolak bila daftar berubah atau berisi paket yang dipakai MacPanel
macpanel update panel                             # versi MacPanel dan hasil pembaruan terakhir; memasang: macpanel update apply panel
macpanel update apply newver:mise:<alat>@<seri>   # pasang seri baru berdampingan (node@28, python@3.15); default tidak berubah
macpanel update apply newver:php:<seri>           # PHP seri baru (mis. 8.7): seri lama dilepas ke php@X.Y, semua FPM berdampingan
macpanel update pin <formula> [--off]             # tahan formula Homebrew (mis. composer) agar tidak ikut naik versi mayor
macpanel php rotate [--dry-run]                   # lepas seri PHP lama dari formula php ke php@X.Y (berdampingan)
```
Perintah yang memasang, memperbarui, atau menghapus paket memakai satu kunci bersama, termasuk `macpanel ext` dan penggantian versi database. Selama salah satunya berjalan, yang lain ditolak dengan pesan; ulangi setelah selesai.

## Sistem
```
macpanel sys folder [folder]                      # isi satu folder: ukuran tiap bagian dan kapan terakhir dipakai (JSON)
macpanel sys procs [--all] | disk | volumes | exposure | security | docker | dns | stats | kill | hw | ssd | net [--dns-name nama]
```

## Ruang disk dan memori (`macpanel clean`, `macpanel mem`)

Tersedia juga di panel: **Sistem > Ruang disk** dan **Sistem > Memori**. Semua perintah `macpanel clean` yang menghapus atau memindahkan mengikuti aturan yang sama:

- Tanpa `--apply` hanya pratinjau. Tidak ada yang memakai `sudo`.
- Yang diterima hanya **id** dari `scan`, bukan jalur. Sasarannya dicek ulang tepat sebelum dihapus atau dipindahkan. Symlink hanya dihapus tautannya, bukan targetnya.
- Yang tidak bisa dipastikan aman dilewati dan alasannya disebut, misalnya karena aplikasinya sedang berjalan atau daftar proses tidak terbaca. Folder yang ditolak macOS dilaporkan, bukan dianggap kosong.
- Installer, aplikasi, dan berkas jadwal dipindahkan ke **Tempat Sampah**, bukan dihapus permanen. "Put Back" di Finder tidak tersedia; kembalikan dengan menyeretnya dari sana.
- Di panel, menghapus meminta verifikasi ulang kata sandi (sebagian juga kata konfirmasi) dan tercatat di Aktivitas. Token API tidak bisa memicu penghapusan.

### Cache
- `macpanel clean scan`: mengukur lokasi yang dikenal, ditambah subfolder langsung `~/Library/Caches` dan `~/.cache` yang ditemukan otomatis, lalu menyimpan hasilnya. Hanya membaca. Ukuran yang tidak terbaca ditandai "sebagian", tidak ditebak.
- `macpanel clean last`: menampilkan hasil analisis terakhir.
- `macpanel clean run <id> [<id> ...] [--apply]`: membersihkan entri. Tingkat Hati-hati juga butuh `--confirm-careful`, dan cache kelas Tinjau butuh `--confirm-review`. Kelas Terkunci (cache sistem Apple, aplikasinya sedang berjalan, tidak terbaca penuh) tidak pernah dihapus.
- `macpanel clean whitelist list|add <id>|remove <id>`: daftar **perlindungan**. Entri yang dilindungi tidak pernah dibersihkan, walau disebut langsung di `macpanel clean run`. Di panel: tombol **Lindungi** di tiap baris. Bila berkas daftarnya (`~/.config/macminiops/clean-whitelist.json`) rusak, pembersihan berhenti; perbaiki atau hapus berkas itu.
- `macpanel clean history [--limit N]`: 200 pembersihan terakhir beserta total ruang yang dibebaskan. Yang disimpan hanya id, ukuran, dan alasan dilewati, bukan jalur berkas. Di panel: kartu **Riwayat pembersihan**.

| Tingkat | Isi | Perlakuan |
|---|---|---|
| Aman | cache yang dibuat ulang otomatis (Go, Homebrew, npm, pnpm, pip/uv, Composer, node-gyp, golangci-lint, Chrome, Puppeteer, cache proxy npm), versi lama paket Homebrew, image Docker yatim dan cache build di atas 7 hari, Tempat Sampah, log lama berputar | bisa dipilih langsung; yang dihapus isinya, foldernya tetap ada |
| Hati-hati | folder sekali pakai di `backup/`; semua cache build Docker (build berikutnya lebih lambat); cache image Colima (dipakai untuk membuat ulang disk boot VM; Colima tidak mengunduhnya ulang sendiri) | satu per satu; di panel nama folder harus diketik ulang |
| Hanya ditampilkan | Dokumen, situs, data database, backup rutin, data Docker, Aplikasi | tidak pernah dihapus |

Entri Docker hanya bisa diukur dan dibersihkan selagi Docker menyala.

### Installer lama
`macpanel clean installers scan` dan `macpanel clean installers trash <id> [<id> ...] [--apply]`: installer (`.dmg`, `.pkg`, `.mpkg`, `.iso`, `.xip`) di `~/Downloads` dan `~/Desktop` (satu tingkat subfolder). Berkas tersembunyi dan yang diubah kurang dari 10 menit lalu tidak ikut. Di panel: kartu **Installer lama**.

### Aplikasi
`macpanel clean apps scan|last` dan `macpanel clean apps remove <id> [<id> ...] [--apply]`: aplikasi milik Anda di `/Applications` dan `~/Applications`, paling banyak 10 sekaligus. Di panel: kartu **Aplikasi**.

- **Ikut dipindahkan**: sisa aplikasi itu di `Library/Caches`, `Library/Saved Application State`, `Library/HTTPStorages`, dan `Library/WebKit`.
- **Dipertahankan** dan hanya dilaporkan: `Application Support`, `Preferences`, `Containers`, dan LaunchAgent berlabel sama.
- **Tidak bisa dipilih**: yang butuh admin (misalnya dari App Store), dipasang lewat Homebrew (hapus di **Sistem > Paket**, supaya catatan Homebrew ikut terhapus), dilindungi (`com.apple.*` serta aplikasi akses jarak jauh dan jaringan, misalnya Tailscale dan Cloudflare), sedang berjalan, atau tidak bisa diperiksa.

### Jadwal yang programnya hilang
`macpanel clean agents scan` dan `macpanel clean agents disable|trash <id> [<id> ...] [--apply]`: LaunchAgent di `~/Library/LaunchAgents` yang programnya sudah tidak ada, sehingga gagal setiap kali waktunya tiba. Di panel: kartu **Jadwal otomatis (LaunchAgent)**.

- `disable` menghentikan jadwalnya dan mengganti nama berkasnya menjadi `.plist.disabled`. Untuk mengaktifkannya lagi, kembalikan namanya lalu login ulang.
- `trash` menghentikannya lalu memindahkan berkasnya ke Tempat Sampah.
- Label `com.macminiops.*` dan `com.apple.*` dilindungi. Jadwal yang programnya tidak bisa dipastikan tidak pernah disentuh.

### Dependensi proyek
`macpanel clean purge scan|last` dan `macpanel clean purge run <id> [<id> ...] [--apply]` menghapus `node_modules` dan `vendor` milik proyek yang tidak aktif. Keduanya bisa dipasang ulang dari lockfile (`npm install`, `composer install`). Penghapusannya **permanen**, tetapi berkas proyek dan lockfile tidak disentuh. Di panel: kartu **Dependensi proyek**.

Pencarian dimulai dari folder rumah (kedalaman 6, paling lama 60 detik). `~/Library`, folder tersembunyi, `~/MacPanel`, symlink, dan disk lain dilewati. Sebuah folder hanya bisa dihapus bila semua syarat ini terpenuhi:

- proyeknya punya lockfile (`package-lock.json`, `npm-shrinkwrap.json`, `pnpm-lock.yaml`, `yarn.lock`, `bun.lock(b)`, atau `composer.lock`);
- **tidak dilayani nginx**, termasuk oleh situs yang dimatikan. Bila konfigurasi nginx tidak terbaca, semuanya dianggap dilayani;
- **tidak dipakai proses**: tidak ada proses yang folder kerjanya di dalam proyek. Bila daftar proses tidak terbaca, semuanya dianggap dipakai;
- **tidak aktif 30 hari**: tidak ada perubahan pada folder proyek, isi tingkat atasnya, lockfile, atau `.git`. Perubahan di dalam `node_modules` dan `vendor` tidak dihitung.

### Pemeliharaan
`macpanel clean optimize scan` dan `macpanel clean optimize run <id> [<id> ...] [--apply]` menjalankan dua tugas. Di panel: kartu **Pemeliharaan**.

- `op:saved-state`: menghapus folder `*.savedState` di `~/Library/Saved Application State` yang tidak berubah 30 hari atau lebih.
- `op:ql-cache`: mengosongkan cache thumbnail Quick Look. Ukuran yang dilaporkan adalah selisih nyata sebelum dan sesudah, termasuk 0.

Tugas yang butuh `sudo` atau memutus jaringan (flush DNS atau routing, reindex Spotlight, font cache) sengaja tidak ada.

### File besar dan disk eksternal
- `macpanel clean large scan` dan `macpanel clean large last`: 50 berkas terbesar (200 MB ke atas) di folder rumah, paling lama 60 detik. Hanya membaca. Ukurannya adalah ruang yang benar-benar terpakai di disk. `~/Library`, Tempat Sampah, symlink, dan disk lain dilewati. Bila waktunya habis, hasilnya ditandai tidak lengkap. Di panel: kartu **File besar**. Nama yang memuat hash panjang (misalnya di `.git/objects/pack`) disamarkan di sana dan tidak punya tombol salin; cari berkas itu di Finder berdasarkan ukurannya.
- `macpanel sys vol scan /Volumes/<nama>` dan `macpanel sys vol last`: pemakaian tiap folder di akar satu disk eksternal yang terpasang dan berkas 200 MB ke atas, paling lama 180 detik. Hanya membaca.
- `macpanel sys drive list`: disk eksternal yang tercolok beserta volumenya, terpasang atau belum, dan disk image yang terpasang di `/Volumes` (JSON).
- `macpanel sys drive check <id> [--eject]`: apakah volume (atau seluruh disk fisiknya) aman dilepas: Docker yang berjalan, backup yang berjalan, berkas yang terbuka (JSON).
- `macpanel sys drive mount <id>`, `macpanel sys drive unmount <id> [--force]`, `macpanel sys drive eject <id> [--force]`: pasang, lepas (disk tetap tercolok), atau keluarkan disk fisiknya. `<id>` adalah pengenal volume seperti `disk5s1`; disk internal ditolak. `--dry-run` hanya menampilkan perintahnya. `--force` hanya melewati berkas yang masih terbuka, tidak pernah Docker atau backup yang berjalan.

### Memori
- `macpanel mem top`: ringkasan memori, pemakai terbesar per layanan, dan saran penghematan. Sarannya hanya menyebut layanan opsional yang berjalan dan versi PHP-FPM yang tidak dipakai nginx.
- `macpanel mem swap`: swap terpakai dan total, RAM bebas, tekanan memori menurut macOS, dan sampai 8 proses yang memegang memori terkompresi atau swap terbesar beserta jenisnya. Hanya membaca (JSON).

macOS memakai RAM kosong sebagai cache berkas, jadi angka "terpakai" yang tinggi belum berarti masalah. Lihat **tekanan memori** dan swap.

## Tailscale (`macpanel tailscale`, `macpanel uninstall --level 4`)

Dari luar rumah, panel dan SSH dijangkau lewat Tailscale, jadi Tailscale diperlakukan terpisah dari tingkat 1-3.

- `macpanel tailscale status`: terpasang atau tidak, daemon sistem, dan status Tailscale. Hanya membaca.
- `macpanel tailscale devices`: perangkat di Tailscale Anda (nama, OS, IP Tailscale, online) sebagai JSON. Hanya membaca; dipakai panel untuk memberi nama pada IP sesi dan untuk daftar perangkat yang boleh membuka panel.
- `macpanel tailscale install`: rencana pemasangan (paket Homebrew + daemon sistem yang hidup sejak boot). Tambahkan `--apply` untuk menjalankan. Langkah `sudo` dipanggil per langkah dengan perintah tetap. Login ke Tailscale (`tailscale up`) membuka browser dan **harus Anda lakukan sendiri**; tidak pernah dijalankan otomatis.
- `macpanel tailscale start|stop|restart --apply`: menjalankan, menghentikan, atau memulai ulang daemon (layanan sistem, butuh sudo). `macpanel tailscale down --apply`: keluar dari Tailscale tanpa menghentikan daemon. Tanpa `--apply` hanya rencana. `stop` dan `down` memutus akses jarak jauh, jadi menolak berjalan dari sesi SSH yang lewat Tailscale kecuali dengan `--allow-remote-cut`.
- Bila Tailscale dipasang sebagai aplikasi (Tailscale.app), perintah yang mengubahnya ditolak: login, sambungan, dan nyala otomatisnya diatur di aplikasi itu.
- `macpanel uninstall --level 4`: melepas **hanya** Tailscale (hentikan daemon, hapus paket). Panel, situs, database, backup, dan `/etc/resolver` tidak diubah. Tanpa `--apply` hanya rencana.

Pengaman tingkat 4: akses jarak jauh berakhir setelahnya, jadi perintah menolak berjalan dari sesi SSH yang masuk lewat Tailscale (sesi akan putus di tengah jalan) kecuali `--allow-remote-cut`, dan meminta Anda mengetik ulang nama mesin. Perangkat tetap tercatat di admin console Tailscale sampai Anda menghapusnya di sana. Versi aplikasi (bukan Homebrew) dilepas lewat Finder.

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

# API dan agen AI

Hampir semua yang dapat dilakukan di panel juga tersedia lewat API, sehingga skrip atau agen AI dapat mengendalikan panel. Yang sengaja tertutup disebut di bawah. Ada tiga jalur: perintah `panelctl`, MCP untuk agen AI, dan HTTP langsung.

## Token API
Buat di **Pengaturan > Token API** (butuh kata sandi ulang), atau di Terminal Mac ini:
```
alias panel=~/MacPanel/server/panel/panel
panel token create <pengguna> --name <nama> --scope read|operate|full [--days 90]
panel token list
panel token revoke <id>
```
Token tampil **sekali** dan hanya hash-nya yang disimpan. Berlaku 1 sampai 365 hari (bawaan 90), maksimal 10 aktif per akun, dapat dicabut kapan saja. Pemakaian terakhir (waktu dan IP) tercatat, dan setiap aksi ubah tercatat di Aktivitas sebagai `api_call` dengan nama token.

| Tingkat | Boleh |
|---|---|
| `read` | Hanya membaca (GET). Log aplikasi dan PHP sebuah situs (`kind=app`, `kind=php`), log worker, cron, dan container, antrean Laravel, serta query lambat database, butuh `full`, karena bisa memuat data pengunjung |
| `operate` | Membaca, dan aksi yang tidak butuh verifikasi ulang: menambah situs dan database, mengubah pengaturan situs, mengaktifkan situs, membuat dump, memasang versi PHP atau runtime, menyalakan layanan atau container, memulai ulang worker |
| `full` | Semua di atas, plus aksi yang butuh verifikasi ulang: deploy, hapus, jeda situs, hentikan atau mulai ulang layanan, ubah config, pasang aplikasi, jalankan backup, pasang pembaruan. Penghapusan wajib menyertakan `confirm` berisi nama target |

Akun hanya-baca selalu mendapat tingkat `read`. **Tidak pernah tersedia lewat token**, apa pun tingkatnya:
- login, 2FA, kata sandi, profil, sesi, perangkat tepercaya, dan manajemen token (`/api/auth`, `/api/me`);
- riwayat login dan perangkat yang boleh membuka panel (`/api/security`), serta pengelolaan akun panel (`/api/accounts`);
- kredensial database (`creds`), kata sandi root database (`/api/dbroot`), dan isi `.env` situs;
- notifikasi ponsel (`/api/notify`);
- sambungan keluar salinan uji (`/api/sites/{name}/preview/net`);
- melihat isi folder di Mac (`/api/sys/folder`, `/api/backups/folders/browse`);
- mengubah hal berikut (membacanya boleh): user database, ambang peringatan, tanda layanan yang disengaja terbuka, pembersihan disk, pemulihan dan uji pulih backup, pengingat repo git, pengingat dan jadwal pemeriksaan celah paket, melepas atau memindai disk eksternal, lokasi data Docker, log kunjungan situs (menghapus dan masa simpannya), serta riwayat (pekerjaan, peringatan, jejak audit, dan masa simpannya).

Fitur yang butuh kata sandi login Mac (mis. domain lokal, WARP, DNS terenkripsi) tetap memintanya di badan permintaan. Jangan berikan kata sandi itu ke skrip atau agen.

Perlakukan token seperti kata sandi: jangan ditempel ke chat atau repo, simpan di pengelola rahasia, dan cabut bila bocor.

## panelctl
```
panelctl whoami                     # siapa saya, tingkat token
panelctl routes [--filter /api/db]  # daftar endpoint yang tersedia
panelctl sites | dbs | services | backups | alerts | system
panelctl hw [--range 1h|24h|7d]     # suhu, kipas, daya, tekanan memori, SSD, perkiraan disk penuh
panelctl netmon [--range 1h|24h|7d] # Tailscale, internet, DNS
panelctl audit | jobs [--limit N] [--cursor C] [-q teks]   # riwayat berhalaman, terbaru dulu
panelctl site-add <nama> <folder|port> [--php 8.4]
panelctl site-action <nama> enable|disable           # disable: token full
panelctl site-remove <nama> --confirm <nama>        # token full
panelctl db-create <nama> [--engine mariadb|mysql|pgsql] [--env <berkas .env>]
panelctl db-dump <nama> [--engine ...]
panelctl db-drop <nama> --confirm <nama> [--engine ...]   # token full
panelctl service <id> start|stop|restart             # stop, restart: token full
panelctl backup-run                                  # token full
panelctl settings | set --name "..." --theme dark
panelctl get /api/...       panelctl post /api/... '{"kunci":"nilai"}'
panelctl job <id>                    # status satu pekerjaan
panelctl --wait ...         # tunggu aksi latar belakang selesai
panelctl mcp                # server MCP untuk agen AI (lihat di bawah)
```
Keluaran selalu JSON; kode keluar 0 bila sukses, 1 bila ditolak atau gagal, 2 bila salah pakai. Konfigurasi:
- `PANEL_URL` (bawaan: akhiran domain Mac ini, mis. `https://panel.lab`; di komputer lain isi sendiri bila akhirannya bukan `.lab`)
- `PANEL_TOKEN`, atau simpan token di `~/.config/macpanel/token` dengan izin 0600 (izin lebih longgar ditolak)
- `PANEL_CA`: berkas CA lokal bila perangkat belum memercayainya (mkcert terdeteksi otomatis)

Dari komputer lain, perintah ini hanya jalan bila perangkat itu ada di jaringan privat yang sama dan DNS-nya mengenali `panel.lab`.

## Agen AI lewat MCP
Agen yang mengenal MCP (Model Context Protocol), seperti Claude Code dan Hermes, dapat memakai panel lewat `panelctl mcp`. Agen mendapat daftar alat yang tetap, bukan akses bebas ke API. Tidak ada port yang dibuka: agen menjalankan perintah itu sendiri, dan perintah itu memakai API dengan token Anda.

1. Buat token tingkat `read` di **Pengaturan > Token API**.
2. Simpan token di Mac ini. Jalankan perintah berikut di Terminal, tempel token, lalu tekan Enter. Token tidak tampil dan tidak masuk riwayat Terminal:
```
mkdir -p ~/.config/macpanel
read -rs T; (umask 077; echo "$T" > ~/.config/macpanel/token); chmod 600 ~/.config/macpanel/token; unset T
```
3. Sambungkan agennya:
```
claude mcp add --scope user macpanel -- /opt/homebrew/bin/panelctl mcp
hermes mcp add macpanel -- /opt/homebrew/bin/panelctl mcp
```
Untuk agen lain, isi konfigurasi MCP-nya:
```
{"mcpServers": {"macpanel": {"command": "/opt/homebrew/bin/panelctl", "args": ["mcp"]}}}
```
Jangan menulis token di konfigurasi agen. Setelah mengganti token, sambungkan ulang agennya. Lakukan juga bila panel sedang tidak terjangkau saat agen dibuka, karena saat itu hanya alat tingkat `read` yang terlihat.

| Tingkat token | Alat yang terlihat oleh agen |
|---|---|
| `read` | `whoami`, `get_system`, `list_alerts`, `list_sites`, `get_site`, `get_site_logs`, `get_site_deploys`, `list_databases`, `list_services`, `list_tasks`, `list_backups`, `list_updates`, `get_waf_status`, `get_job` |
| `operate` | Semua di atas, plus `add_site`, `resume_site`, `create_database`, `dump_database`, `start_service` |
| `full` | Semua di atas, plus `pause_site`, `deploy_site`, `stop_service`, `run_backup`, `get_task_runs`. `get_site_logs` juga membaca log aplikasi dan PHP |

- Menjeda situs, deploy, serta menghentikan atau memulai ulang layanan wajib menyertakan `confirm` berisi nama yang sama.
- **Sengaja tidak ada alatnya**: menghapus, memulihkan, memasang pembaruan, mengubah firewall, akses, atau WAF, membuka situs ke publik, serta membaca `.env` dan kredensial. Kata sandi database baru tidak diberikan ke agen; lihat di **Database**, tombol **Akses**.
- Deploy dan backup berjalan di latar belakang. Agen mengikutinya dengan `get_job`.

### Seberapa besar kepercayaan yang diberikan
Mulailah dengan `read`, dan naikkan hanya bila perlu.
- **Yang membatasi agen adalah tingkat token, bukan daftar alatnya.** Agen yang boleh menjalankan perintah di Mac ini juga dapat membaca berkas token dan memakai `panelctl` untuk semua yang boleh dilakukan token itu. Dengan token `full`, itu termasuk menghapus situs dan database.
- Isi log ditulis oleh pengunjung dan bisa memuat kalimat yang mencoba menyuruh agen. Alat menandainya sebagai data, tetapi agen tetap bisa keliru. Karena itu biarkan agen bertanya sebelum memakai `pause_site`, `stop_service`, dan `deploy_site`.
- Setiap aksi ubah tercatat di Aktivitas dengan nama token. Beri tiap agen token sendiri, supaya terlihat siapa yang melakukannya dan bisa dicabut satu per satu.

### Dari komputer lain
Agen di komputer lain dapat menjalankan `panelctl mcp` di Mac ini lewat SSH. Token tetap di Mac ini, dan tidak ada yang perlu dipasang di komputer itu:
```
claude mcp add --scope user macpanel -- ssh mac /opt/homebrew/bin/panelctl mcp
```
`mac` adalah nama Mac ini di `~/.ssh/config` komputer tersebut. SSH harus masuk dengan kunci, tanpa menanyakan apa pun; coba dulu dengan `ssh mac /opt/homebrew/bin/panelctl whoami`. Tulis jalur lengkapnya, karena lewat SSH perintah Homebrew tidak ditemukan dengan nama pendek.

## HTTP langsung
Kirim header `Authorization: Bearer <token>` ke `https://panel.lab/api/...`. Tidak perlu cookie atau CSRF. `GET /api/routes` mengembalikan daftar endpoint. Kolom `min_scope` menyebut tingkat token yang dibutuhkan. Bila `min_actions` ada, tingkat itu hanya cukup untuk aksi yang disebut di sana (untuk log situs: nilai `kind`); sisanya di rute yang sama butuh `full`. Aksi latar belakang (pasang, backup, deploy) menjawab `202` dengan `job`; pantau di `GET /api/jobs/<id>`.

Contoh:
```
curl --cacert rootCA.pem -H "Authorization: Bearer $PANEL_TOKEN" https://panel.lab/api/sites
```

## Respons galat
| Kode | Arti |
|---|---|
| 401 | Token tidak valid, kedaluwarsa, atau dicabut |
| 403 | Tingkat token kurang, atau rute memang tidak tersedia lewat token |
| 429 | Terlalu banyak percobaan dari satu alamat; tunggu beberapa menit |

# Docker

Docker bersifat opsional dan tidak memakai sumber daya sampai dipasang dan dijalankan. Panel memakai **Colima**: mesin virtual ringan tanpa aplikasi GUI, berjalan di latar belakang lewat launchd.

## Memasang dan menjalankan
1. Menu **Aplikasi**, cari **Docker (Colima)**, lalu **Pasang**. Panel memasang Colima, Docker CLI, dan plugin Compose lewat Homebrew (butuh internet).
2. Klik **Mulai**. Start pertama mengunduh image VM dan bisa beberapa menit.
3. Menu **Docker** membuka tab Aplikasi (katalog), Container, Proyek Compose, dan Image.

Mesin virtual dibatasi 2 CPU, 4 GB RAM, dan 40 GB disk. Dari komputer Anda, **hanya folder wwwroot** yang dibagikan ke VM, bukan seluruh folder rumah. Mencopot Docker menghapus VM-nya. Container, image, dan volume disimpan dan dipakai lagi bila Docker dipasang ulang; hasil pencopotan menyebut foldernya bila Anda ingin menghapusnya sendiri.

## Container
Tab **Container** menampilkan nama, image, status dan lama berjalannya, port, serta pemakaian CPU dan RAM. Anda dapat menjalankan, menghentikan, memulai ulang, melihat log, dan menghapus container. Menghapus butuh verifikasi ulang dan mengetik ulang namanya. Data di volume tidak ikut terhapus saat container dihapus.

## Proyek Compose
Taruh `compose.yaml` (atau `docker-compose.yml`) di folder situs, misalnya `wwwroot/<nama>`. Tab **Proyek Compose** menampilkannya; **Jalankan** menjalankan `docker compose up -d`, **Hentikan** menjalankan `down`.

Agar tetap aman, berkas diperiksa sebelum dijalankan. Hanya opsi yang dikenal panel yang diterima; yang **ditolak** antara lain:
- `privileged` (juga di `post_start` dan `pre_stop`), `cap_add`, `devices`, `sysctls`, `provider`, dan `use_api_socket`;
- `network_mode`, `pid`, atau `ipc` yang memakai host atau container lain (`service:<nama>` di berkas yang sama boleh);
- `security_opt` selain `no-new-privileges`;
- mount, `env_file`, `secrets`, `configs`, dan folder build di luar wwwroot, atau yang memuat `docker.sock`;
- port yang tidak diikat ke `127.0.0.1`. Tulis `"127.0.0.1:8080:80"`, bukan `"8080:80"` atau `"80"`.

Untuk membuka aplikasi container lewat HTTPS, buat situs **Proxy** ke port tersebut di menu Website.

## Image
Tab **Image**: tarik image (nama huruf kecil, tag boleh huruf besar, mis. `nginx:1.27`), hapus image, dan buang image tanpa nama (sisa build) dengan **Bersihkan sisa build**.

## Lokasi data Docker

Kartu **Lokasi data Docker** menunjukkan di disk mana image, container, dan volume disimpan (disk data VM Colima), lalu bisa memindahkannya ke **Internal** atau ke disk eksternal yang sedang terpasang. Disk boot VM dan konfigurasi Colima tetap di internal; program Homebrew dan database native tidak pernah dipindah.

- Tujuan yang bisa dipilih dibaca dari disk yang terpasang sekarang. Disk dengan format selain APFS (misalnya exFAT), disk yang hanya bisa dibaca, atau yang ruangnya kurang tetap tampil, tetapi tidak bisa dipilih, beserta alasannya.
- **Pindahkan** (ketik `pindah`) berjalan di latar: Docker dihentikan, data disalin dan dibandingkan per byte, Docker dialihkan ke lokasi baru, lalu dinyalakan lagi dan container yang tadi berjalan dicek. Bila Docker gagal menyala, panel kembali ke lokasi lama.
- Lokasi lama **tidak dihapus**; ia muncul sebagai cadangan. Hapus lewat **Hapus cadangan** (ketik `hapus`) setelah Docker terbukti normal. Selama cadangan ada, pemindahan berikutnya ditolak.
- Data di disk eksternal: disk itu harus terpasang sebelum Docker dinyalakan, dan jangan dicabut saat Docker berjalan. Bila disk itu belum terpasang, **Nyalakan Docker** (dan `macpanel service start|restart docker`) menolak dengan pesan yang menyebut nama disknya; nyala otomatis saat login menunggu dan mencoba lagi tiap 30 detik sampai disk terpasang. Pertama kali, macOS menampilkan dialog izin *Removable Volumes* untuk colima di layar Mac; klik Izinkan (atau System Settings > Privacy & Security > Files & Folders). Tanpa izin itu Docker berhenti di tahap membaca disk tanpa pesan galat.
- Dari Terminal: `macpanel docker location status|move <internal|/Volumes/nama>|forget-backup`.

## Menghentikan Docker

Di halaman Docker, tombol **Matikan Docker** ada di baris status (kanan chip versi dan jumlah container). Dialognya menyebut container yang sedang berjalan dan ikut berhenti. Nyalakan dan matikan berjalan sebagai pekerjaan di latar (boot VM bisa 1 sampai 5 menit), jadi tidak terputus oleh batas waktu permintaan; progresnya ada di **Pekerjaan** di bilah atas.

Saat Anda menekan **Hentikan** atau **Mulai ulang** pada Docker di halaman Aplikasi, dialog menampilkan apa yang ikut berhenti: berapa container yang berjalan, proyek Compose atau container lepas apa saja, dan situs nginx yang bergantung padanya. Daftar dibagi per halaman (5 baris) supaya dialog tidak memanjang. Daftar hanya membaca, jadi bila gagal terbaca penghentian tetap bisa dilanjutkan.

Setelah Docker berhenti, situs yang berjalan di dalamnya menjawab error (502) sampai Docker dinyalakan lagi. Panel mengenalinya lewat port loopback di berkas compose proyek, dan memunculkan peringatan **"<situs> menunggu Docker"** (bukan kerusakan situs) dengan tautan ke halaman Docker. Situs yang error padahal Docker berjalan tetap menjadi peringatan penting. Container dengan kebijakan restart otomatis (`unless-stopped`) kembali sendiri saat Docker dinyalakan.

## Yang sengaja tidak ada
- Menjalankan `docker run` dengan argumen bebas, dan shell di dalam container. Akses ke Docker setara akses administrator di VM, jadi panel hanya menyediakan aksi yang sudah dibatasi di atas.
- Memasang, membuat, atau menghapus volume dan network dari panel.

## Aplikasi (katalog)

Tab **Aplikasi** adalah katalog aplikasi Docker siap pasang, mirip toko aplikasi di panel hosting. Daftarnya berupa tabel dengan kolom cari, tab kategori satu baris (pemantauan, database, developer, produktivitas, jaringan, penyimpanan, dan tab **Terpasang**; tab bisa digeser ke samping), serta halaman (8 aplikasi per halaman). Pencarian ikut mencari kategori. Tiap baris menampilkan estimasi RAM dari manifest (perkiraan, bukan ukuran nyata) supaya Anda tahu sebelum memasang; di Mac dengan RAM terbatas, tidak semua aplikasi sebaiknya berjalan bersamaan.

**Tidak ada yang berjalan sebelum Anda menekan Pasang.** Katalog hanya daftar; memasang adalah tindakan terpisah.

### Isi katalog bawaan (dikurasi)

| Kategori | Aplikasi |
|---|---|
| Pemantauan | Uptime Kuma |
| Database | pgAdmin, phpMyAdmin, Redis Insight |
| Developer | Gitea, Mailpit |
| Penyimpanan | RustFS (S3 lokal) |
| Produktivitas | Vaultwarden, n8n |
| Jaringan | AdGuard Home |

ScopeWeaver juga ada di katalog. Ia dibangun dari kode sumber, bukan image jadi.

Aplikasi di tabel memakai image jadi. Port semua aplikasi hanya di `127.0.0.1`, dan situsnya `https://<nama>.lab` hanya terbuka lewat Tailscale. Kata sandi dan kunci dibuat acak saat pemasangan dan ditulis ke `.env` aplikasi (mode 600). Catatan khusus tiap aplikasi (login pertama, port tambahan) tampil di dialog Pasang dan di kartu setelah berjalan.

Yang sengaja **tidak** ada: aplikasi yang butuh akses socket Docker (mis. Portainer, Dozzle) karena setara akses root; kebijakan keamanan panel menolak mount `docker.sock`. Daftar dan log container sudah ada di tab Container. MinIO juga tidak ada karena image resminya sudah dihentikan pembuatnya; RustFS dipakai sebagai penggantinya.

### Pasang dan hapus

- **Pasang**: pilih versi dari daftar tertutup di manifest (versi dipin, bukan `latest`), lalu panel menyiapkan compose, `.env`, mengunduh image, menyalakan container, membuat situs nginx, dan menguji bahwa aplikasinya menjawab. Bila jaringan memutus unduhan, panel mengulang otomatis. Pemasangan berjalan di latar belakang: aman menutup atau memuat ulang halaman, dan kemajuannya terlihat di baki pekerjaan (pojok kanan bawah) serta di menu **Aktivitas** (lihat bagian Pekerjaan di latar belakang di bab Akun dan keamanan). Aplikasi berbasis kode sumber (mis. ScopeWeaver) mengambil rilis dari GitHub dan membangunnya; itu bisa 10 sampai 20 menit dan sekitar 3 GB.
- **Hapus**: container dan situs dihapus, tetapi data, `.env`, dan volume **disimpan** supaya bisa dipasang lagi dengan cepat. Centang **Hapus juga semua data** (wajib mengetik ulang id aplikasi) untuk menghapus volume, image, dan folder secara permanen.
- **Perbarui**: bila ada rilis baru, aplikasinya muncul di halaman **Pembaruan**, saringan **Aplikasi**. Lihat bagian Memperbarui aplikasi di bawah.
- Aplikasi yang sedang berhenti punya tombol **Jalankan**. Yang sudah dihapus tetapi datanya disimpan punya tombol **Hapus data**.
- Kunci API (misalnya kunci 9Router) diisi sendiri di berkas `.env` aplikasi, tidak lewat panel. Untuk ScopeWeaver isi juga nama modelnya (`SCOPEWEAVER_LLM_MODEL`). Setelah diisi, jalankan ulang dari tab Proyek Compose.
- Hanya pasang aplikasi keamanan seperti ScopeWeaver untuk menguji sistem milik sendiri atau yang Anda punya izin tertulis.

### Memperbarui aplikasi

Halaman **Pembaruan** menawarkan rilis baru untuk aplikasi katalog yang terpasang, di saringan **Aplikasi**. Untuk ScopeWeaver, versinya dibaca dari rilis di GitHub; perubahan yang belum dirilis tidak ditawarkan. Untuk aplikasi berbasis image, versinya mengikuti katalog, jadi yang baru muncul sesudah MacPanel diperbarui.

Bila Docker sedang mati, tombolnya **Nyalakan Docker**. Sesudah Docker menyala, tombol **Upgrade** muncul di tempat yang sama. Docker tetap menyala sesudah pembaruan; matikan lagi dari halaman **Docker** bila tidak dipakai.

1. Versi baru dibangun atau diunduh dulu, selagi versi lama tetap berjalan.
2. Aplikasi berhenti sebentar dan datanya disalin ke `backup/docker-update` di folder MacPanel. Dua salinan terakhir tiap aplikasi disimpan.
3. Versi baru dinyalakan dan diuji. Bila tidak menjawab, kode, image, dan data versi lama kembali seperti semula.

`.env` tidak diubah. Perubahan yang Anda buat sendiri di berkas compose atau Dockerfile bawaan aplikasi tidak terbawa ke versi baru, begitu juga program yang dipasang sendiri di dalam container. Bila Mac mati di tengah pembaruan, jalankan lagi: versi lama dikembalikan dulu. Salinan itu ada di disk yang sama, jadi backup biasa tetap perlu. Aplikasi dari sumber katalog tambahan hanya ditampilkan, tanpa tombol, karena isinya perlu Anda tinjau dulu.

### Sumber katalog tambahan

Anda bisa menambah repo Git berisi aplikasi lain (kartu **Sumber katalog tambahan** di bawah daftar). Tiap aplikasi adalah dua berkas: `<id>.json` (nama, deskripsi, kategori, port, daftar tag, variabel `.env`) dan `<id>.compose.yml` (memakai `{tag}` dan `{port}`). Karena isinya dari pihak lain, aturannya ketat:

- Alamat wajib `https`, tanpa nama pengguna atau kata sandi, bukan IP mentah.
- Hanya jenis **image** (tanpa kode untuk dibangun dan tanpa tambalan). Aplikasi bawaan tidak bisa ditimpa.
- Folder dan situs dipaksa sama dengan id, port 1024 sampai 65535, nama variabel dibatasi, ukuran berkas dibatasi. Entri yang melanggar ditolak dan ditampilkan alasannya.
- Aplikasinya ditandai **belum diverifikasi**. Sebelum memasang, dialog menampilkan image, port, volume, dan nama variabel `.env`, dan Anda harus mencentang persetujuan. Kebijakan keamanan panel tetap diperiksa saat memasang (port hanya `127.0.0.1`, tanpa privileged, tanpa `docker.sock`), dan aplikasi katalog hanya boleh memakai folder, volume, dan jaringannya sendiri.
- Menghapus sumber tidak menyentuh aplikasi yang sudah terpasang darinya.

Percayai hanya repo yang Anda kenal atau sudah Anda baca isinya. Image yang dipanggil manifest tetap berasal dari registry publik.

Dari Terminal: `macpanel docker app list|versions|inspect|install|remove|source`.

## Pemecahan masalah

- **Docker tidak hidup lagi setelah Mac dimulai ulang**: sakelar **Nyala otomatis** di halaman Docker mengatur apakah Docker (VM Colima, 4 GB RAM) naik sendiri setelah Anda login di Mac. Secara bawaan **nonaktif** agar RAM tidak terpakai tanpa perlu. Aktifkan bila Anda menjalankan container yang harus selalu hidup. Pengaturan ini tidak menyalakan atau mematikan Docker saat ini, dan meminta verifikasi ulang. Dari Terminal: `macpanel service autostart docker on|off|status`.
- **Docker belum berjalan**: tekan **Nyalakan Docker** di halaman Docker (start pertama bisa beberapa menit); log ada di menu Aplikasi dan `~/Library/Logs/colima.log`.
- **Compose ditolak kebijakan**: pesan menyebut layanan dan baris yang melanggar; ubah berkas sesuai daftar di atas.
- **Disk VM penuh**: di tab Image, hapus image yang tidak Anda pakai lagi lewat **Hapus** di barisnya. **Bersihkan sisa build** hanya membuang image tanpa nama. Cache build lama dibersihkan di **Sistem > Ruang disk**.

# Proxy dan Cloudflare WARP

Tab **Sistem > Proxy** mengatur lewat mana aplikasi di Mac keluar ke internet: langsung, atau lewat koneksi yang Anda pilih (akun atau langganan Trojan/VLESS dan sejenisnya, Tor, Cloudflare WARP, atau proxy kustom). Situs yang Anda kunjungi lalu melihat IP koneksi itu. Ini **bukan anonimitas**: pemilik koneksi itu tetap bisa melihat lalu lintasnya.

## Kartu di panel

- **Status**: "Keluar lewat: ..." atau "Langsung, tanpa proxy", IP keluar yang terakhir diukur (disamarkan; hasil yang lebih lama dari 15 menit tidak ditampilkan), satu sakelar **Proxy**, pilihan aplikasi mana yang ikut, dan **Cek IP**.
- **Koneksi**: semua koneksi yang Anda punya. Satu yang dipilih. Tombol, hasil uji, dan pengaturan tiap koneksi ada di **Rincian**.
- **Perlindungan**: mode ketat dan WebRTC di browser, serta satu baris keadaan DNS terenkripsi dengan tautan ke tab DNS.

### Dua cakupan: sebagian atau semua aplikasi

Di bawah sakelar ada satu pilihan, **Aplikasi yang lewat proxy**. Memilih saja belum mengubah apa pun.

| | Aplikasi yang mengikuti proxy macOS | Semua aplikasi |
|---|---|---|
| Yang ikut | Umumnya Chrome, Safari, dan aplikasi Mac | Juga alat terminal, Go/Node, dan aplikasi dengan pengaturan sendiri |
| Yang tidak ikut | Alat terminal, UDP, panggilan video | Tailscale, jaringan rumah, situs `.lab` (sengaja langsung) |
| UDP ke internet | Tetap langsung | Ikut lewat koneksi bila terbukti membawanya, selain itu ditutup |
| Persiapan | Tidak ada | Sekali, dengan kata sandi login Mac |

Hanya satu cakupan yang berlaku. Bila **Semua aplikasi** menyala, ia yang menentukan. Mematikan sakelar **Proxy** mematikan keduanya. Lihat "Semua aplikasi" di bawah.

### Proxy sistem macOS

Pada cakupan pertama, sakelar mengarahkan aplikasi yang mengikuti pengaturan proxy macOS (umumnya Chrome, Safari, dan browser Chromium lain) ke koneksi yang dipilih. **Bawaan mati.** Alamat lokal, jaringan rumah, Tailscale, dan domain `.lab` dikecualikan (bypass) supaya panel dan situs lokal tetap terbuka. Pengaturan proxy lama (termasuk proxy kantor) disimpan dan dikembalikan persis saat dimatikan.

Sakelar terkunci selama belum ada koneksi yang dipilih, atau koneksi yang dipilih belum tersambung.

### Cek IP

Membandingkan IP yang terlihat situs luar tanpa proxy dan lewat koneksi yang dipilih. Alamat ditampilkan sebagian. Untuk WARP, hasilnya "IP berubah" hanya bila IP berbeda dan WARP benar-benar aktif. **IP tanpa proxy belum tentu IP rumah**: bila router memakai VPN sendiri, itulah yang terukur. Cek ini bisa dijalankan sebelum proxy sistem dinyalakan; selama sakelar mati, aplikasi tetap keluar langsung.

### Siapa yang ikut proxy sistem

Proxy sistem hanya berlaku untuk lalu lintas web (TCP) dari aplikasi yang memilih mengikutinya. Alat command-line (`curl`, `git`, `brew`, `npm`), program Go/Node, aplikasi dengan pengaturan proxy sendiri (misalnya Firefox bila proxy-nya diatur di dalam Firefox), dan lalu lintas UDP (WebRTC, game, layar jarak jauh) **tidak** ikut. Karena WebRTC tidak ikut, situs seperti whoer.net bisa tetap menampilkan IP tanpa proxy; lihat "WebRTC di browser" di bawah.

## Koneksi: akun atau langganan, Tor, WARP, proxy kustom

Tiap koneksi hanya menyediakan satu port lokal di `127.0.0.1`. Tambahkan lewat **Tambah koneksi**.

| Koneksi | Biaya | Catatan |
|---|---|---|
| Akun atau langganan | Dari penyedia Anda | Trojan, VLESS (termasuk Reality), VMess, Shadowsocks, Hysteria2. Tempel tautan, URL langganan, atau YAML Clash. Memakai `mihomo` dari Homebrew. |
| Tor | Gratis | Dipasang lewat Homebrew. Lambat, IP berganti, banyak situs memblokir exit Tor, dan scan keamanan lewat Tor bisa terdeteksi sebagai serangan. Baru "siap" setelah bootstrap 100%. |
| Cloudflare WARP | Gratis | Aplikasi Cloudflare yang dipasang di Mac. Tampil di daftar hanya bila terpasang. |
| Proxy kustom | Dari Anda | HTTP, HTTPS, atau SOCKS5, boleh dengan login. |

Proxy gratis publik sengaja tidak disediakan: operatornya bisa melihat lalu lintas Anda, dan banyak yang dipasang untuk mengintip atau menyuntik konten.

- **Memilih:** tekan **Pilih** pada koneksi yang sudah tersambung. Selama proxy menyala, koneksi baru diuji dulu. Bila tidak sampai ke internet, koneksi lama tetap dipakai. Koneksi yang sedang dipakai tidak bisa dihentikan atau dihapus.
- **Satu keadaan per koneksi:** **Siap** berarti tersambung dan bisa dipilih. **Dipilih** berarti akan dipakai begitu proxy sistem dinyalakan. **Dipakai** berarti lalu lintas memang sedang lewat koneksi itu. **IP tidak berubah** berarti IP keluarnya sama dengan IP tanpa proxy, jadi koneksi itu tidak mengubah IP Anda; Status menuliskannya juga. Salah satu sebabnya bisa VPN di router yang keluar lewat server yang sama. Panel hanya tahu kedua IP itu sama, bukan sebabnya. Perbandingannya memakai alamat utuh di Mac, yang tampil hanya sebagian.
- **Uji:** keluar lewat koneksi itu dan membandingkan dengan IP langsung (disamarkan). Untuk Tor juga diverifikasi lewat `check.torproject.org`. Bila hasilnya "sama", koneksi itu tidak mengubah IP yang terlihat.
- **Proxy kustom dengan login:** login disimpan di berkas izin 600 dan dipakai oleh penerus lokal (`gost`, dipasang lewat Homebrew). Login tidak masuk ke argumen proses, ke registry, ke status yang dikirim ke panel, maupun ke container Docker.
- Yang bisa dibuktikan panel hanyalah IP keluar koneksi; panel tidak bisa memeriksa isi lalu lintas aplikasi.

### Nama dan perubahan

Saat menambah, kolom **Nama** terisi dari akun yang ditempel. Bila kosong, panel memakai nama dari langganan, atau jenis dan alamat tersamar. Nama hanya untuk tampilan: id, port, dan pilihan koneksi tidak berubah saat Anda menggantinya.

**Ubah** di **Rincian** mengganti nama, atau isinya:

- **Akun atau langganan:** tempel tautan, URL langganan, atau YAML yang baru. Kolomnya selalu kosong karena yang tersimpan tidak pernah dikirim ke browser; kosongkan bila tidak diubah.
- **Proxy kustom:** skema, alamat, port, dan login. Bila alamatnya diganti, login harus diisi lagi atau dihapus, supaya login lama tidak terkirim ke alamat baru.
- **Tor:** hanya nama. WARP tidak bisa diganti namanya.

Isi baru **diuji dulu** selagi yang lama tetap berjalan. Bila tidak menjawab, tidak ada yang berubah. Proxy sistem tidak dimatikan selama proses ini, jadi aplikasi tidak keluar tanpa proxy.

### Menghapus koneksi

Semua koneksi bisa dihapus dari **Rincian**, termasuk yang dipilih.

- Selama proxy menyala lewat koneksi itu, penghapusan **ditolak**, karena aplikasi akan tiba-tiba keluar tanpa proxy. Dialognya menawarkan mematikan proxy dulu.
- Setelah koneksi yang dipilih dihapus, **tidak ada** koneksi yang dipilih. Panel tidak memilihkan yang lain.
- **VPS lewat SSH** dari versi lama tampil sebagai "Tidak didukung lagi". Koneksi itu tidak pernah dijalankan dan hanya bisa dihapus; LaunchAgent lamanya ikut dihapus. Kunci di `~/.ssh` dan akun di VPS tidak disentuh.
- Akun atau langganan: akun, kata sandi, dan URL langganannya ikut dihapus dari Mac dan tidak bisa dikembalikan.
- WARP: menghapus berarti mencopot aplikasi Cloudflare dari Mac; lihat "Pasang dan hapus WARP" di bawah.

## Akun atau langganan (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Pilih **Tambah koneksi**, jenis **Akun atau langganan**, lalu tempel salah satu:

- **Tautan akun**, satu per baris: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` atau `hy2://`.
- **Satu URL langganan.** Jawabannya boleh YAML Clash, daftar tautan, atau daftar tautan yang di-base64.
- **YAML Clash**, berkas penuh atau hanya bagian `proxies:`.

Panel menyimpannya, menjalankannya, dan menguji servernya. Satu tempelan menjadi **satu koneksi**, berapa pun servernya. Bila paket `mihomo` belum ada, koneksinya tetap tersimpan dan **Rincian** menawarkan pemasangannya.

**Server di dalam koneksi.** Satu koneksi bisa berisi beberapa server, dan hanya satu yang dipakai pada satu waktu. Koneksi dengan satu server hanya menampilkan nama, jenis, alamat tersamar, dan jedanya. Bila ada beberapa, **Rincian** menampilkan "Server di koneksi ini":

- **Otomatis** memakai yang tercepat dan pindah sendiri bila server itu mati.
- **Pakai server ini** mengunci satu server (**Manual**). Panel tidak pindah sendiri; **Kembali ke otomatis** membatalkannya. Mengganti server hanya memutus sambungan lewat koneksi itu.
- **Uji jeda semua server** mengukur ulang. Pencarian dan saringan jenis muncul bila servernya lebih dari 10.
- Nama server bisa diganti. Pada akun yang ditempel, server juga bisa ditambah (hanya disimpan bila menjawab) atau dihapus. Daftar server langganan diatur penyedianya, jadi hanya namanya yang bisa diubah.

**Langganan.** **Perbarui langganan** mengunduh daftar terbaru; panel tidak memperbaruinya sendiri. Daftar lama tetap dipakai bila unduhan gagal atau isinya kosong. Kuota dan masa berlaku tampil bila penyedia mengirimnya.

**Sertifikat.** Sertifikat server selalu diperiksa. Bila akun meminta sebaliknya (`allowInsecure`, `skip-cert-verify`), panel berhenti dan bertanya dulu. Untuk server bersertifikat sendiri, sertakan sidik jarinya (SHA-256, 64 angka heksadesimal): `fingerprint` di YAML, atau `pcs=` di tautan Trojan/VLESS dan `pinSHA256=` di tautan Hysteria2. Dengan sidik jari, hanya sertifikat itu yang diterima.

**Yang diambil dari langganan hanya daftar servernya**, dengan isian yang dikenal. Aturan, DNS, TUN, skrip, dan pengaturan lain diabaikan. Server yang menunjuk ke Mac ini ditolak; alamat jaringan pribadi atau Tailscale hanya diterima dari akun yang Anda tempel sendiri. Langganan harus https, kecuali Anda menyetujui http. Batasnya 600 server dan 5 MB.

**Rahasia.** Akun dan URL langganan disimpan di berkas izin 600, tidak ditampilkan lagi, dan tidak masuk argumen proses, log, atau catatan aktivitas. Panel hanya menampilkan nama server, jenis, dan alamat tersamar.

**Bila gagal tersambung**, alasannya tampil di koneksi itu. Sebagian protokol tidak memberi tahu bahwa kata sandi salah: server hanya memutus sambungan, dan panel menuliskannya apa adanya. Uji yang gagal dan sudah lewat 30 detik diulang sendiri saat statusnya dibaca, jadi satu gangguan sesaat (misalnya tepat sesudah Mac dimulai ulang) tidak menempel.

Penyedia akun bisa melihat situs mana yang Anda tuju. Lewat proxy sistem hanya lalu lintas web (TCP) yang ikut; UDP ikut pada cakupan **Semua aplikasi** bila servernya membawanya.

## Cloudflare WARP

Mode, alamat proxy, sambung, putus, dan hapus WARP ada di **Rincian** baris Cloudflare WARP. IP Cloudflare dipakai bersama dan sering dikenali sebagai WARP.

### Mode WARP

WARP punya dua cara kerja. Mode **terowongan penuh** mengambil alih rute dan DNS seluruh komputer. Bila komputer juga memakai Tailscale, keduanya bertabrakan: Tailscale kehilangan UDP dan menjadi offline, sehingga akses jarak jauh lewat alamat Tailscale ikut putus. Mode **Proxy** hanya membuat terowongan untuk aplikasi yang diarahkan ke proxy SOCKS5 lokal, tanpa menyentuh rute atau DNS sistem, jadi Tailscale tetap normal.

| Mode di Rincian | Yang lewat WARP | Cara menyalakan |
| --- | --- | --- |
| Penuh | TCP dan UDP, semua aplikasi | **Buka Semua aplikasi**, lalu nyalakan di kartu Status |
| Proxy | TCP saja, aplikasi yang mengikuti proxy | **Terapkan mode** |
| Hanya DNS (DoH, DoT) | Pertanyaan DNS saja, IP tidak disembunyikan | **Terapkan mode** |

`macpanel warp mode` hanya menerima `proxy`, `doh`, dan `dot`; mode terowongan penuh (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) **ditolak** di sana. Bila mode Penuh dinyalakan langsung dari aplikasi WARP, kartu Status menulis bahwa semua aplikasi lewat WARP, sakelar **Proxy** tetap mati, dan Mode ketat tidak menjaganya. Satu-satunya yang memakai terowongan penuh adalah cakupan **Semua aplikasi**, yang mengecualikan server Tailscale lebih dulu dan mengembalikan modenya sendiri.

### Pasang dan hapus WARP

Bila WARP belum terpasang, pilih **Tambah koneksi**, jenis **Cloudflare WARP**. Panel mengunduh paket resmi Cloudflare lewat Homebrew (checksum diperiksa), memeriksa bahwa tanda tangannya dari Cloudflare, memasangnya dengan installer macOS, mendaftar, dan mengatur mode **Proxy**. WARP sengaja **belum disambungkan**: instalasi baru bawaannya terowongan penuh yang memutus Tailscale, jadi mode Proxy dipasang lebih dulu dan menyambung adalah langkah terpisah.

- Pemasangan butuh kata sandi login Mac **sekali**. Panel meneruskannya lewat stdin ke satu perintah tetap, tidak menyimpan atau mencatatnya, menyamarkannya dari keluaran, dan membatasi percobaan salah (5 kali per 10 menit, bersama dengan helper firewall).
- Memasang WARP mendaftarkan Mac ini ke Cloudflare, dan berarti Anda menerima ketentuan layanannya (`https://www.cloudflare.com/application/terms/`). Ini berlaku juga untuk `macpanel warp install`.
- macOS bisa meminta persetujuan ekstensi jaringan di Pengaturan Sistem. Itu harus Anda setujui sendiri di layar; panel tidak bisa melakukannya.
- **Hapus** (ketik ulang `warp`) memutus WARP, menghapus registrasi, lalu mencopot aplikasi lewat penghapus resmi Cloudflare. Ditolak selama proxy sistem menyala lewat WARP. Pendaftaran baru dibuat bila dipasang lagi.
- Pemasangan yang berhenti di tengah, misalnya karena pendaftarannya gagal, dilanjutkan dengan **Selesaikan pemasangan** di **Rincian** baris Cloudflare WARP, atau `macpanel warp install` di Terminal. Paketnya tidak diunduh ulang.

## Penjaga otomatis

Proxy sistem yang menunjuk ke koneksi mati akan memutus internet di aplikasi yang mengikutinya. Karena itu, saat proxy sistem menyala, sebuah LaunchAgent kecil memeriksa koneksi yang dipilih tiap beberapa detik, apa pun jenisnya. Gangguan beberapa detik diabaikan; penjaga baru bertindak bila koneksi tidak melayani **45 detik berturut-turut**: proxy sistem dimatikan dan pengaturan lama dikembalikan, jadi aplikasi keluar tanpa proxy. Bila Anda tidak mau itu terjadi, nyalakan **Mode ketat**.

Untuk akun atau langganan, "melayani" berarti server yang dipakai menjawab uji kecil lewat koneksi itu, bukan hanya port lokalnya terbuka. Dalam mode Otomatis, server lain dicoba dulu.

Penjaga tetap berjalan, dan begitu koneksi melayani stabil **30 detik** proxy sistem dinyalakan lagi otomatis (paling lama 12 jam, setelah itu nyalakan sendiri dari kartu Status). Nyala ulang otomatis dibatalkan bila Anda mematikan proxy sistem sendiri, memutus WARP saat WARP yang dipilih, atau menghapus koneksi yang dipilih.

Cakupan **Semua aplikasi** lewat WARP tidak memakai proxy sistem, karena terowongan penuh WARP tidak punya port proxy. Saat Anda pindah ke sana, proxy sistem dimatikan tanpa peringatan.

Selama proxy dimatikan penjaga, peringatan muncul di lonceng semua halaman, kecuali bila **Semua aplikasi** menyala. Selama 6 jam setelah menyala lagi, kartu Status menyebut dari jam berapa sampai jam berapa proxy itu mati. Aplikasi yang sudah terbuka selama proxy mati, terutama browser, bisa tetap memakai koneksi langsung: tutup lalu buka lagi aplikasinya. Kejadian tercatat di `~/Library/Logs/macminiops-warp-guard.log` (hanya kejadian, tidak ada baris rutin).

## Mode ketat

Bawaannya mati. Selama menyala, penjaga **tidak** mematikan proxy sistem saat koneksinya mati. Proxy sistem tetap menunjuk ke koneksi itu, jadi aplikasi yang mengikutinya kehilangan internet, bukan keluar tanpa proxy.

Saat menahan, Status menulis "Internet ditahan" dengan tiga pilihan: **Sambungkan lagi**, **Pilih koneksi lain**, atau **Matikan proxy** (aplikasi lalu keluar tanpa proxy). Peringatannya juga muncul di lonceng. Alamat lokal, jaringan rumah, Tailscale, dan `.lab` tetap langsung.

| Kejadian | Yang terjadi |
|---|---|
| Koneksi menjawab lagi | Internet kembali sendiri |
| Mac atau penjaga dimulai ulang | Proxy sistem tetap menyala; lalu lintas ditahan sampai koneksinya siap |
| Memilih koneksi lain | Koneksi baru diuji dulu, lalu proxy sistem diarahkan ke sana. Bila gagal, tetap ke koneksi lama |
| Menghentikan atau menghapus koneksi yang dipakai | Ditolak sampai proxy sistem dimatikan |
| Mematikan proxy sistem | Selalu bisa. Mode ketat tetap tersimpan untuk pemakaian berikutnya |
| Mematikan mode ketat saat menahan | Penjaga segera mematikan proxy sistem; panel bertanya dulu |

**Yang tidak dijaga** pada cakupan proxy sistem: aplikasi yang tidak mengikuti proxy sistem (alat terminal, UDP, aplikasi dengan pengaturan proxy sendiri), dan jaringan yang baru muncul sesudah proxy sistem dinyalakan, misalnya adaptor yang baru dicolok. Untuk menjaga aplikasi lain juga, pakai cakupan **Semua aplikasi**; mode ketat yang sama berlaku di sana.

## Semua aplikasi

Meneruskan sambungan TCP semua aplikasi di Mac ke koneksi yang dipilih. Secara teknis ini antarmuka TUN yang dijalankan `mihomo`.

### Menyiapkan dan menyalakan

1. Di kartu Status pilih **Semua aplikasi**, isi kata sandi login Mac, lalu tekan **Siapkan**. Kata sandi dipakai sekali lewat `sudo` dan tidak disimpan. Yang tadinya mati tetap mati. Bila disiapkan ulang selagi menyala, semua aplikasi keluar tanpa proxy sekitar setengah menit, lalu koneksi yang sama dinyalakan lagi; bila gagal, kartu Status dan lonceng peringatan mengatakannya. Kalau ingin membaca skripnya dulu, buka **Lewat Terminal saja**.
2. Nyalakan sakelar **Proxy**. Panel memeriksa koneksinya sekitar setengah menit, lalu mode ini tetap menyala sampai Anda matikan. Biarkan halamannya terbuka selama itu.
3. Bila pemeriksaannya gagal, atau panel tidak terjangkau lagi dari perangkat Anda, mode ini mati sendiri dalam 3 menit dan jaringan kembali seperti sebelumnya.

Baru setelah pemeriksaannya lulus, mode ini menyala lagi sesudah Mac dimulai ulang. Batas waktu ditegakkan layanan di Mac, jadi tetap berlaku walau panel, Tailscale, atau internet mati.

**Hentikan darurat**, di Terminal Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`. **Hapus:** matikan proxy, buka **Batas dan cara menghentikan Semua aplikasi**, lalu tekan **Hapus dari Mac ini** (kata sandi login Mac diminta sekali). Sesudah dihentikan darurat, layanannya baru dimuat lagi bila Mac dimulai ulang atau disiapkan lagi, dan mode ini tetap mati sampai Anda menyalakannya lagi.

### Berlapis dengan VPN di router

VPN di router (misalnya OpenClash) dan Semua aplikasi adalah dua lapisan yang bisa dipakai bersama:

- **Lapisan router** mencakup perangkat di jaringan rumah, sesuai aturan router itu. Ia tidak ikut bila Mac memakai jaringan lain.
- **Lapisan Mac** mencakup aplikasi di Mac ini, di jaringan mana pun. Situs melihat IP koneksi yang dipilih.
- Tailscale dan jaringan rumah **tidak** lewat lapisan Mac. Server VPN Anda juga dihubungi langsung dari Mac, jadi lewat router seperti biasa.
- Panel **tidak bisa memeriksa** lapisan router. "IP tanpa proxy" yang diukur panel bisa saja sudah IP VPN router.

### Bila koneksinya mati

| Kejadian | Mode ketat menyala | Mode ketat mati |
|---|---|---|
| Koneksi tidak menjawab | Semua aplikasi ditahan sampai pulih | Sesudah 45 detik aplikasi keluar tanpa proxy; menyala lagi setelah pulih |
| Program TUN berhenti sendiri | Rute penahan yang sudah terpasang menolak lalu lintas; dicoba lagi sendiri | Aplikasi langsung keluar tanpa proxy; dicoba lagi, menyerah sesudah tiga kali gagal |
| Pemeriksaan saat menyalakan tidak selesai dalam 3 menit | Jaringan kembali biasa | Jaringan kembali biasa |
| Hentikan darurat atau mematikan proxy | Jaringan kembali biasa | Jaringan kembali biasa |

Selama ditahan, Tailscale, jaringan rumah, dan `.lab` dirancang tetap jalan.

**Saat lalu lintas masih bisa keluar tanpa proxy, juga dalam mode ketat:**

- beberapa detik pertama saat boot, sebelum layanannya berjalan;
- sambungan yang sudah terbuka sebelum mode ini dinyalakan, sampai ditutup;
- aplikasi yang mengikat diri ke Wi-Fi atau kabel;
- selama bagian root dipasang ulang.

Bila mode ketat mati, panel sendiri mengirim satu pertanyaan kecil ke Cloudflare (`1.1.1.1`) di luar proxy, saat akan memblokir seseorang secara otomatis atau saat Anda menekan **Periksa sekarang**. Lihat "Internet rumah Anda" di bab Akun dan keamanan.

### Batas lain

- **UDP** (panggilan video, game) ikut lewat koneksi. Panel menguji dulu apakah koneksinya benar-benar membawa UDP; bila tidak, UDP ditolak, bukan dibocorkan, dan kartu Status mengatakannya. Tor tidak membawa UDP.
- **IPv6** ke internet ditolak, dan aplikasi beralih ke IPv4. Pengecualian: Cloudflare WARP membawa IPv6 sendiri.
- **Cloudflare WARP** berpindah ke terowongan penuh selama Semua aplikasi menyala, karena proxy lokalnya hanya membawa TCP. Server Tailscale dikecualikan lebih dulu, dan bila Tailscale tetap terputus, penyalaannya dibatalkan. Koneksi antar perangkat Tailscale bisa lewat relay, jadi layar jarak jauh bisa terasa lebih lambat. Modenya kembali ke Proxy saat dimatikan. `ping` dijawab di Mac sendiri, jadi jedanya bukan jeda sebenarnya.
- **DNS** milik macOS ikut lewat koneksi, jadi operator jaringan tidak bisa membaca atau membelokkannya. Nyalakan **DNS terenkripsi** di tab DNS: DNS otomatis dari router tetap ditanyakan ke router, di luar koneksi. Selama Cloudflare WARP yang dipakai, WARP sendiri yang menangani DNS (lewat Cloudflare) dan penyedia pilihan Anda dipakai lagi sesudahnya. Bila DNS jaringan menjawab dengan alamat pengganti `198.18.x.x` (fake-IP dari router), mode ini menolak menyala dengan alasan itu.
- **Mode WARP.** Bila yang dipilih koneksi lain dan aplikasi WARP terpasang, WARP harus dalam mode Proxy. Bila tidak, mode ini menolak menyala, karena keduanya berebut rute.
- **Container Docker** keluar lewat proses di Mac, jadi seharusnya ikut. Buktikan dengan memeriksa IP dari dalam container.
- **Cek IP** tidak bisa mengukur IP tanpa proxy selama mode ini menyala.

### Yang berjalan sebagai root

Panel dan `macpanel` tidak pernah memegang root. Yang berjalan sebagai root hanya skrip di `/Library/MacPanelTun` dan salinan `mihomo` di folder yang sama, semuanya milik root dan tidak bisa ditulis akun Anda. Salinan itu diterima hanya bila sidik jari SHA-256-nya cocok dengan yang tertulis di skrip. `brew upgrade` tidak mengubahnya; bila rilis MacPanel membawa versi baru, panel meminta penyiapan ulang.

Akun Anda hanya bisa mengirim permintaan pendek (coba, pertahankan, ganti, matikan) berisi nomor port dan alamat IP server VPN. Akun, kata sandi, dan nama server tidak dikirim. Program lain yang berjalan di akun Anda juga bisa mengirim permintaan itu, jadi mode ini melindungi dari salah jalur, bukan dari malware di Mac.

## WebRTC di browser

Panggilan video di browser (WebRTC) bisa memakai UDP langsung, di luar proxy sistem, sehingga situs bisa membaca IP Anda tanpa proxy. Cakupan **Semua aplikasi** menutup jalur ini untuk semua browser. Bagian **WebRTC** di kartu Perlindungan hanya menampilkan browser yang terpasang. Menutupnya bisa membuat panggilan video gagal atau lebih lambat.

| Browser | Yang bisa dilakukan |
|---|---|
| Firefox | Sakelar di panel. Mematikan WebRTC sepenuhnya lewat kebijakan Firefox di akun Anda, tanpa hak administrator. Nilai sebelumnya disimpan dan dikembalikan saat dimatikan. Berlaku setelah Firefox dibuka ulang. |
| Chrome, Edge | Atur sendiri: pasang ekstensi Google **WebRTC Network Limiter**, lalu pilih **Use my proxy server (if present)** di tiap profil. |
| Brave | Atur sendiri: `brave://settings/privacy`, **WebRTC IP handling policy**, **Disable non-proxied UDP**. |
| Safari | Tidak ada pengaturan resmi yang ditemukan. Pakai browser lain untuk situs yang tidak boleh mengetahui IP Anda tanpa proxy. |

Panel tidak membuat sakelar untuk Chrome, Edge, dan Brave. Aturan yang wajib diikuti browser itu hanya bisa dipasang lewat profil perangkat dengan hak administrator, dan panel tidak memegangnya.

Ini hanya menutup satu jalur. Situs masih bisa mengenali Anda dari akun yang masuk, cookie, zona waktu, dan ciri browser.

## DNS terenkripsi

Menyembunyikan IP belum cukup bila DNS masih bocor. DNS biasa (port 53) tidak terenkripsi, dan sebagian operator jaringan **mencegatnya lalu mengalihkannya ke resolver mereka sendiri**, bahkan saat komputer bertanya ke `1.1.1.1`. Akibatnya situs pemeriksa bisa menampilkan resolver ISP, walau IP web sudah berubah. Mode `proxy` WARP, misalnya, menyelesaikan nama situs lewat resolver sistem, jadi nama itu ikut dicegat.

Kartu **DNS terenkripsi** di **Sistem > DNS** memasang rantai lokal: resolver macOS, lalu dnsmasq, lalu `dnscrypt-proxy` yang berbicara DNS-over-HTTPS ke penyedia pilihan (Cloudflare, Quad9, atau Google). DoH tidak bisa dibelokkan seperti DNS biasa.

- **Menyalakan:** tekan **Nyalakan DNS terenkripsi**, pilih penyedia, lalu ketik kata sandi login Mac. Kata sandi dipakai sekali untuk satu langkah `sudo` (memulai ulang dnsmasq) dan tidak disimpan. Panel memasang `dnscrypt-proxy` lewat Homebrew bila belum ada.
- **Aman dari salah pasang:** DNS sistem baru diganti setelah rantai terbukti menjawab dan nama `*.lab` tetap terjawab. Bila ada tahap yang gagal, semua diurungkan dan DNS sistem tidak disentuh.
- **Penjaga dan cadangan:** dnsmasq mencoba DoH lebih dulu dan hanya jatuh ke DNS biasa penyedia yang sama bila DoH tidak menjawab (mis. setelah Mac dimulai ulang, sebelum login, saat agen DoH belum berjalan), supaya internet dan Tailscale tidak putus. Bila seluruh rantai mati sekitar satu menit padahal internet hidup, DNS semula dipakai **sementara** dan kartu menampilkan "Menyala, tertahan"; begitu rantai pulih, DNS kembali terenkripsi sendiri. Selama **Semua aplikasi** menyala, yang dipakai sementara adalah DNS biasa penyedia yang sama lewat koneksi, bukan DNS router. Jaringan yang belum siap (Mac baru menyala, internet putus) tidak mengubah apa pun. Selama jalur cadangan atau DNS semula dipakai, DNS tidak terenkripsi.
- **Mematikan:** satu tombol, tanpa kata sandi. DNS tiap layanan jaringan dikembalikan persis seperti semula (termasuk "otomatis").
- **Uji pencegatan:** membandingkan resolver yang terlihat situs luar lewat DNS biasa dan lewat DoH. "Dicegat" berarti resolvernya berbeda dan tidak memperkenalkan diri sebagai penyedia yang dituju. Bila salah satu jalur tidak menjawab, hasilnya "belum bisa disimpulkan", bukan tebakan. Selama **Semua aplikasi** menyala tidak ada yang perlu diuji, karena DNS biasa pun dijawab lewat koneksi.

Batas yang perlu diketahui: operator tetap bisa melihat bahwa Anda memakai DNS terenkripsi, hanya namanya yang tidak terbaca; penyedia DoH yang Anda pilih bisa melihat nama yang dicari; dan dnsmasq juga meneruskan nama non-`.lab` ke DoH bagi perangkat yang memakainya sebagai DNS lewat Tailscale. Situs uji bisa menampilkan resolver lama beberapa saat karena cache.

## Aplikasi Docker (lewat Terminal)

Container Docker tidak mengikuti proxy sistem. Tab Proxy tidak punya kartu untuk ini; bila sebuah aplikasi masih diarahkan ke proxy dari panel, tab menampilkan pemberitahuan dengan tombol untuk mematikannya. Selebihnya lewat `macpanel warp app status | on | off`, yang memakai koneksi yang dipilih.

- **Aplikasi katalog yang mendukung proxy** (saat ini ScopeWeaver): `macpanel` menulis alamat `socks5://host.docker.internal:<port>` ke pengaturan aplikasi lalu memulai ulang container-nya. Proxy yang Anda pasang sendiri disimpan dan dikembalikan persis saat dimatikan.
- **Proyek Docker Compose lain:** berkas compose Anda **tidak diubah**. `macpanel` membuat berkas tambahan di `~/.config/macminiops/warp-compose/<proyek>.yaml` berisi variabel proxy dan membuat ulang service yang berjalan. Data di volume aman; data yang hanya ada di dalam container hilang. Mematikan menghapus berkas itu dan membuat ulang service dengan berkas asli. Proyek di luar folder rumah Anda, atau berupa symlink, ditolak.
- Menyalakan hanya bisa bila koneksi yang dipilih melayani dan **terjangkau dari dalam container**; `macpanel` mengujinya dulu.
- Setelah berganti koneksi, aplikasi yang sudah menyala masih memakai koneksi lama; matikan lalu nyalakan lagi.
- Yang terbukti hanya pengaturannya terpasang dan proxy terjangkau. Sebagian aplikasi mengabaikan variabel proxy.

## Dari terminal

```
macpanel warp sysproxy on | off | status     # proxy sistem lewat koneksi yang dipilih
macpanel warp strict on | off | status       # mode ketat
macpanel tun status                          # cakupan Semua aplikasi
macpanel tun setup | remove                  # siapkan atau hapus (kata sandi login Mac)
macpanel tun script install | remove         # cetak skripnya saja, untuk dibaca lalu dijalankan dengan sudo
macpanel tun trial                           # nyalakan 3 menit; mati sendiri bila tidak dipertahankan
macpanel tun keep | off                      # pertahankan, atau matikan
macpanel webrtc status                       # browser terpasang dan yang bisa diatur
macpanel webrtc on | off firefox
macpanel warp ip                             # IP tanpa proxy vs lewat koneksi yang dipilih (disamarkan)
macpanel egress status                       # semua koneksi; active: null = tidak ada yang dipilih
macpanel egress add tor | custom ...         # daftarkan koneksi (belum dijalankan)
macpanel egress add proxy --name <nama> < akun.yaml                 # akun, URL langganan, atau YAML Clash dari stdin
    [--tls ask|verify|insecure] [--allow-http]               # bawaan ask: berhenti bila akun minta sertifikat tidak diperiksa
macpanel egress start | stop | remove | use | test <koneksi>
macpanel egress servers | delay | refresh <koneksi>               # daftar server, uji jeda semua, perbarui langganan
macpanel egress edit <koneksi> --name=<nama>                      # ganti nama tampil
macpanel egress edit <koneksi> --config-stdin < akun.yaml         # ganti isi: diuji dulu, yang lama tetap bila gagal
macpanel egress server add <koneksi> < akun.txt                   # tambah server ke akun yang ditempel
macpanel egress server rename <koneksi> <server> <nama>
macpanel egress server remove <koneksi> <server>
macpanel egress pick <koneksi> <kunci|nama server|auto>
macpanel egress install-tool tor | custom | proxy   # pasang tor, gost, atau mihomo lewat Homebrew
macpanel warp status                         # status gabungan (JSON)
macpanel warp connect | disconnect
macpanel warp mode proxy                     # proxy | doh | dot; mode terowongan penuh ditolak
macpanel warp install | uninstall [--password-stdin] [--dry-run]
macpanel warp app status                     # aplikasi Docker yang mendukung proxy
macpanel warp app on | off <aplikasi|proyek-compose>
macpanel doh status | on | off | test
```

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
