# Website

Setiap situs dilayani nginx dan dapat diakses di `https://<nama>.lab` dengan sertifikat lokal. Berkasnya ada di `wwwroot/<nama>`.

## Menambah situs
Menu **Website** lalu **Tambah situs**. Pilih jenis:
- **PHP**: Laravel, WordPress, atau PHP biasa; pilih versi PHP.
- **Statis**: HTML, CSS, JS.
- **Proxy**: meneruskan ke aplikasi lokal (Node, Go, Python, container) pada port tertentu.

Nama situs hanya huruf kecil, angka, dan tanda hubung. Nama sistem (misalnya `panel`, `db`) tidak dapat dipakai.

Untuk situs yang membutuhkan `.htaccess`, centang **Layani dengan Apache** (Apache harus sudah dipasang dan menyala di menu Aplikasi).

## Pasang cepat
Tombol **Pasang cepat** membuat proyek Laravel atau WordPress lengkap: folder, database baru, berkas `.env` atau `wp-config.php`, dan situsnya. Anda dapat memilih MariaDB atau MySQL. Bila gagal di tengah, semua yang baru dibuat dibersihkan otomatis.

## Proyek Go, Python, dan Next.js
Di **Pasang cepat**, pilih **Go**, **Python**, atau **Next.js**. Panel membuat:
1. Folder proyek berisi kerangka aplikasi yang langsung jalan (Go: `net/http`; Python: virtualenv `.venv` dan `app.py`; Next.js: `create-next-app` dengan TypeScript, App Router, dan pnpm).
2. **Worker** (proses latar belakang di launchd) yang menjalankan aplikasi di `127.0.0.1` pada port yang dipilih otomatis (3100-3999) atau port yang Anda tentukan, dan hidup kembali bila mati atau setelah restart.
3. Situs proxy `https://<nama>.lab` yang meneruskan ke port itu.

Versi runtime (Go, Python, Node) dapat dipilih; kosong berarti versi bawaan dari menu **Runtime**. Aplikasi hanya mendengarkan `127.0.0.1`; satu-satunya jalur masuk adalah nginx. Bila langkah mana pun gagal (mis. build atau aplikasi tidak menjawab), folder, worker, dan situs yang baru dibuat dibersihkan otomatis.

Tab **Deploy** mengenali proyek ini: Go menjalankan `go build`, Python `pip install -r requirements.txt`, Next.js install dan build dengan pnpm atau npm, lalu **Mulai ulang aplikasi (worker)** me-restart workernya. Menghapus situs ikut menghentikan dan menghapus workernya. Log aplikasi ada di menu **Worker dan cron**.

Untuk proyek yang sudah ada, gunakan **Tambah situs** jenis Proxy dan buat workernya sendiri di **Worker dan cron**.

## Domain lokal (akhiran situs)

Semua situs memakai satu akhiran global, bawaannya `.lab`. Akhiran ini diatur di **Pengaturan, Domain lokal** dan menjadi acuan nginx, sertifikat, DNS lokal, panel, dan teks panduan ini (di mana pun tertulis `.lab`, baca sebagai akhiran Anda).

Untuk menggantinya, tekan **Ganti akhiran** dan ikuti tiga langkah:

1. **Pilih.** Pilih saran (`.lab`, `.test`, `.internal`, `.home.arpa`) atau ketik sendiri. Panel langsung memberi penilaian: *Disarankan*, *Hati-hati* (perlu centang persetujuan), atau *Ditolak*. Ditolak bila akhiran dicadangkan sistem (`.local` bentrok dengan mDNS, `.localhost` hanya jalan di mesin ini) atau akhiran internet nyata/dipaksa HTTPS oleh browser (`.dev`, `.app`, `.com`, kode negara).
2. **Tinjau.** Tabel menampilkan nama baru setiap situs, apa yang ditulis ulang, berkas `.env` dan aplikasi Docker yang perlu Anda sesuaikan, serta nilai split DNS untuk Tailscale.
3. **Konfirmasi.** Ketik ulang akhiran barunya dan masukkan password sudo (dipakai sekali untuk dnsmasq dan `/etc/resolver`, tidak disimpan).

Yang terjadi: konfigurasi lama dicadangkan, sertifikat dibuat ulang, nginx dan dnsmasq ditulis ulang, lalu panel dimulai ulang sebentar. Selama **masa transisi** nama lama dan baru dilayani berdampingan sehingga perangkat yang belum siap tidak terkunci. Bila sesuatu gagal di tengah jalan, semua berkas dikembalikan otomatis.

Setelah masuk ke panel di alamat baru dan semua perangkat memakai akhiran baru, tekan **Selesaikan** untuk mematikan nama lama. Selama transisi belum selesai, **Batalkan** memulihkan seluruh konfigurasi dari cadangan.

Yang tidak diubah otomatis, dan akan dilaporkan di akhir:

- **DNS Tailscale** untuk laptop dan HP: tambahkan split DNS di konsol admin Tailscale dengan nilai yang ditampilkan.
- **Berkas `.env` proyek** (mis. `APP_URL`): panel hanya menyebut nama berkas dan kuncinya, tanpa membaca atau menampilkan nilainya.
- **Aplikasi Docker** yang menyimpan nama domain: nama di berkas compose diganti, tetapi aplikasi perlu dimulai ulang.

Sesi login tidak berpindah antar domain, jadi masuk lagi di alamat baru.

## Membuka situs dari iPhone atau iPad
Sertifikat situs dibuat oleh CA lokal (mkcert) di Mac, jadi perangkat lain menampilkan peringatan sampai CA itu dipercaya. Cukup sekali per perangkat:

1. Sambungkan perangkat ke jaringan privat (Tailscale) dan pastikan Split DNS untuk `.lab` sudah diatur.
2. Di Terminal Mac, jalankan `mkcert -CAROOT` untuk melihat foldernya, lalu kirim berkas `rootCA.pem` ke perangkat, misalnya lewat AirDrop.
3. Di iPhone atau iPad, buka berkasnya, lalu pasang di **Settings > General > VPN & Device Management**.
4. Nyalakan kepercayaannya di **Settings > General > About > Certificate Trust Settings**. Tanpa langkah ini peringatan tetap muncul.

Jangan pernah membagikan `rootCA-key.pem` dari folder yang sama. Siapa pun yang memegangnya bisa membuat sertifikat palsu yang dipercaya semua perangkat Anda. Pasang hanya di perangkat milik Anda.

## Pengaturan per situs
Klik nama situs untuk membuka tab:
| Tab | Fungsi |
|---|---|
| Umum | Versi PHP, folder atau port, preset routing (Laravel, WordPress, statis, SPA), batas upload, batas waktu baca, paksa HTTPS, gzip |
| Domain | Domain tambahan, maksimal 10. Nama `nama.lab` mendapat sertifikat lokal. Nama lain (mis. nama Tailscale Funnel) diterima tanpa sertifikat dan perlu persetujuan bahwa situs bisa terbuka ke publik, karena pembatas tailnet tidak menahan lalu lintas Funnel |
| Akses | Kata sandi dasar (basic auth) dan batas IP |
| .env | Lihat dan ubah berkas `.env` (membutuhkan verifikasi ulang; 3 cadangan terakhir disimpan) |
| Trafik | Ringkasan log akses: permintaan, data terkirim, halaman dan IP teratas |
| Deploy | Tarik kode dari git, composer, npm/pnpm, migrasi; juga webhook GitHub |
| Rewrite | Aturan rewrite dan redirect |
| SSL | Masa berlaku sertifikat dan tombol **Terbitkan ulang sertifikat** |
| Publik | Akses publik sementara (lihat di bawah) |
| Config nginx | Editor konfigurasi dengan riwayat versi dan uji sebelum diterapkan |
| Log | Log akses dan error |

Situs sistem tidak punya tab Deploy dan Publik. Tombol **Kloning** ada di bagian atas halaman situs; tombol jeda ada di daftar situs.

Konfigurasi yang gagal pada `nginx -t` tidak diterapkan.

## Menjeda dan menghapus
- **Jeda** menonaktifkan situs tanpa menghapus berkas.
- **Hapus** menghapus konfigurasi dan sertifikat; folder proyek tidak dihapus. Anda harus mengetik ulang nama situs.
- Situs sistem tidak dapat dijeda atau dihapus.

## Akses publik sementara (tab Publik)
Untuk menguji bersama orang di luar jaringan privat, tab **Publik** membuka satu situs ke internet lewat Cloudflare Quick Tunnel (tanpa akun dan tanpa domain). Pasang dulu **Cloudflare Tunnel** dari halaman Aplikasi.
- Centang konfirmasi, pilih batas waktu (30 menit sampai 24 jam), lalu **Buka ke publik**. Alamat acak `https://…trycloudflare.com` muncul; salin dan bagikan.
- Setiap situs punya listener lokal sendiri, jadi hanya situs itu yang terbuka. Situs sistem dan proxy ke layanan internal ditolak. Berkas tersembunyi (`.env`, `.git`) selalu ditolak.
- Tidak ada login tambahan, alamat berubah setiap dinyalakan, dan tidak ada jaminan ketersediaan. Pakai data uji.
- Mati otomatis saat waktu habis, atau tekan **Matikan sekarang**. Tidak menyala lagi setelah reboot. Situs Apache belum didukung.
- Jumlah situs yang bisa publik bersamaan tidak dibatasi (masing-masing satu proses `cloudflared`).

## Webhook deploy (GitHub)
Di tab Deploy, aktifkan webhook, pilih branch dan langkah deploy yang diizinkan. Panel menampilkan secret satu kali; simpan di pengaturan webhook GitHub. Setiap permintaan diverifikasi tanda tangannya, dan permintaan tidak sah dijawab 404. Penerima webhook mendengarkan hanya di loopback; mengeksposnya ke internet (misalnya lewat tunnel) adalah keputusan Anda dan tidak dilakukan otomatis. Push yang datang saat deploy sedang berjalan dijalankan sekali sesudahnya.
