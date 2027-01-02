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
