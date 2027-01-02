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
