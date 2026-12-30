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
