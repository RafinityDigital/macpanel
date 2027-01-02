# Catatan versi

Yang berubah bagi pemakai panel, dimulai dari versi terbaru.

## 1.18.0 (2 Januari 2027)

Akun operator yang sudah ada mendapat peran **Pengelola**, dengan hak, situs, dan database yang sama seperti sebelumnya.

Bila panel dikembalikan ke versi sebelumnya, hak dan peran nonaktif tidak dikenal di sana: akun berperan buatan sendiri menjadi operator penuh untuk situs yang dipilihkan, dan akun yang perannya nonaktif bisa masuk lagi. Nonaktifkan dulu akunnya bila itu tidak boleh terjadi.

### Baru
- **Peran bisa dibuat sendiri.** Di menu **Pengguna**, tab **Peran**, nyalakan apa saja yang boleh dilakukan: melihat situs, deploy, config, `.env`, salinan uji, webhook, antrean, backup database, kata sandi database, dan catatan login. Mulai dari kosong atau salin yang sudah ada; **Pengelola** dan **Deploy** tersedia sebagai contoh. Situs dan databasenya tetap dipilih per akun.
- Peran bisa dinonaktifkan: semua akunnya langsung keluar dan tidak bisa masuk sampai peran itu diaktifkan lagi.
- Setiap akun hanya melihat menu, tab, dan tombol yang termasuk perannya.
- Saat memilih situs untuk sebuah akun, situs yang belum terisolasi diberi tanda, karena kodenya bisa membaca berkas lain di Mac ini.

### Keamanan
- **Akun hanya-baca tidak lagi melihat login akun lain** di Aktivitas dan di peringatan. Nama yang salah ketik saat masuk juga tidak, karena isinya bisa berupa kata sandi. Token API di bawah tingkat `full` mengikuti aturan yang sama.
- **Pengaturan umum situs meminta kata sandi ulang bila jenis, folder, atau port diubah.** Lewat token API, perubahan itu butuh tingkat `full`. Pengaturan lain tetap seperti sebelumnya.

### Diperbaiki
- **Semua formulir menjelaskan kesalahan dengan cara yang sama.** Isian yang salah bergaris merah dengan alasannya tepat di bawahnya, dalam bahasa panel, dan kursor pindah ke sana. Tombol yang belum bisa ditekan menyebut apa yang kurang. Jawaban server tentang satu isian, misalnya nama yang sudah dipakai, tampil di isian itu.
- Isian di dialog tidak lagi bergeser saat scrollbar muncul atau saat kata sandi ditampilkan.
- Batas query lambat diperiksa sebelum disimpan, dan kata sandi Mac yang salah di **Semua aplikasi** tampil di isiannya.

## 1.17.1 (2 Januari 2027)

Perbaikan ini penting bila Anda memberi seseorang akun operator. Bila akunnya hanya admin, tidak ada yang berubah. Sesudah memperbarui, periksa folder dan domain situs yang diurus operator, karena perubahan sebelumnya tidak dikembalikan.

### Keamanan
- **Operator bisa mengarahkan situsnya ke folder proyek lain, lalu membuka `.env`, log, dan deploy proyek itu.** Jenis, folder, dan port situs, serta domain di luar akhiran lokal, sekarang hanya bisa diganti admin. Ini berlaku di Pengaturan umum, di Config nginx, dan saat memulihkan versi lama. Yang sudah dipasang admin tetap berjalan.
- **Operator bisa menyalin database yang tidak dipilihkan untuknya, lewat nama database di `.env`.** Menyalin isi ke salinan uji, menyalinnya ulang, dan mengembalikan database sekarang hanya bisa untuk database yang dipilih admin di menu **Pengguna**. Bila operator memerlukannya dan databasenya belum dipilihkan, pilihkan di sana. Deploy dengan migrasi tetap jalan bila akun di `.env` bisa membuka databasenya sendiri.
- `panel user role` di Terminal sekarang juga mencabut token API akun itu, sama seperti menu **Pengguna**. `panel token create` menolak akun operator, dan token untuk akun hanya-baca selalu `read`.

### Diperbaiki
- Pemeriksaan sebelum situs dibuka tidak lagi melaporkan arsip yang memang dipakai situs itu, misalnya model suara yang dimuat halamannya. Dump, backup, dan `.env` tetap dilaporkan.
- Operator melihat semua versi PHP yang terpasang, dan menu **Pekerjaan** tidak lagi galat untuk mereka.
- Kartu webhook memberi tahu akun hanya-baca siapa yang bisa membukanya, bukan menampilkan galat.

## 1.17.0 (2 Januari 2027)

### Baru
- **Sedang diserang: situs yang dibanjiri permintaan bisa memeriksa browser setiap pengunjung sebelum situsnya terbuka.** Yang tidak lolos tidak sampai ke aplikasi Anda, dan kecepatan tiap pengunjung dibatasi. Menyala 1 jam, atau 6 jam, 24 jam, atau sampai Anda matikan, dan berakhir sendiri walau panel sedang tidak berjalan. API dan webhook bisa dikecualikan. Selama menyala, pengunjung tanpa JavaScript dan mesin pencari tidak bisa membuka situsnya. Ada di tab **Publik** situs, dan `macpanel public attack` di Terminal.
- **Daftar alamat jahat: jaringan yang sudah dikenal dipakai untuk kejahatan ditolak di semua situs.** Pilih Spamhaus DROP, CINS Army, atau keduanya. Mac Anda mengunduhnya sekali sehari dan mencocokkannya sendiri, jadi alamat pengunjung tidak dikirim ke mana pun. Rumah Anda, Tailscale, dan alamat yang Anda izinkan tidak pernah ditolak. Mati pada awalnya; ada di **WAF > Daftar blokir**, dan `macpanel waf lists` di Terminal.
- Lonceng memberi tahu bila Sedang diserang dibiarkan menyala lebih dari sehari, bila halaman pemeriksanya tidak jalan, dan bila sebuah daftar tidak bisa diperbarui.
- Pengunjung terbaru yang ditolak karena daftar bisa selalu diizinkan dengan satu tombol.

## 1.16.1 (1 Januari 2027)

### Diperbaiki
- **Halaman Pembaruan menawarkan pembaruan aplikasi Docker walau Docker sedang mati, lalu pembaruannya gagal.** Sekarang barisnya menulis bahwa Docker mati dan punya tombol **Nyalakan Docker**. **Upgrade** muncul di tempat yang sama sesudah Docker menyala.
- Dialog sebelum pembaruan itu sekarang menyebutkan bahwa program yang dipasang sendiri di dalam container tidak ikut ke versi baru. Yang disalin hanya folder data dan volumenya.
- Panduan sekarang menyebutkan berapa lama pengunjung bisa menunggu saat pemeriksa isi formulir macet: sekitar 2 detik per kiriman dalam pilihan **Blokir**, 0,2 detik dalam pilihan **Catat saja**.

## 1.16.0 (1 Januari 2027)

### Baru
- **Isi formulir yang dikirim ke alamat publik sekarang diperiksa**, dengan aturan OWASP Core Rule Set. Awalnya yang mirip serangan hanya dicatat. Pilih **Blokir** per situs di tab **Publik**; sebelumnya panel menunjukkan apa saja yang akan ditolak. Isi yang dikirim pengunjung tidak pernah dicatat. Yang lebih besar dari 128 KB dan isi berkas unggahan diteruskan tanpa diperiksa, dan situs tetap terbuka bila pemeriksanya mati.
- Kartu yang sama menampilkan temuannya per halaman dan kolom. **Izinkan** di sebuah temuan menghentikan pemeriksaan itu untuk kolom tersebut saja, misalnya untuk editor yang mengirim HTML.
- **Alamat yang menyerang lewat formulir ikut diblokir otomatis**, yaitu sesudah 10 kiriman dalam 90 detik yang masing-masing membawa macam temuan baru. Mengulang temuan yang sama tidak dihitung, begitu juga temuan di teks panjang, supaya orang yang menulis artikel tidak ikut diblokir.
- Peringatan baru bila pemeriksa isi formulir berhenti dan tidak bisa dinyalakan lagi. Pemeriksanya hanya berjalan selama ada situs yang terbuka ke internet, dan memakai sekitar 50 MB memori.
- Di Terminal: `macpanel waf body`.

### Berubah
- **Log kunjungan tidak lagi menyimpan kata sandi dan kunci yang ada di alamat.** Nilai seperti `token`, `password`, `key`, dan `code` ditulis `***`, juga kunci sekali pakai di `/reset-password/...`. Ini berlaku untuk catatan baru; yang lama hilang sendiri sesuai lama penyimpanan log. Log error nginx tidak bisa disamarkan.

### Diperbaiki
- **Batas blokir otomatis yang baru dipilih tidak langsung berlaku untuk pengunjung yang sudah dihitung.** Sesaat sesudah batasnya dinaikkan, atau sesudah panel dimulai ulang, seseorang masih bisa diblokir dengan batas 20 walau Anda memilih 50. Sesudah batasnya diturunkan, penyerang baru diblokir pada percobaan berikutnya. Ini ada sejak 1.14.0.
- Tanda **Tidak tercatat** di kartu **Ketersediaan** terlihat seperti garis yang nyasar. Sekarang batangnya pucat dan setinggi yang lain.

## 1.15.0 (31 Desember 2026)

### Baru
- **Situs yang dibuka ke internet berjalan terisolasi.** Bila situs itu dibobol, kodenya tidak bisa membaca berkas pribadi Anda, situs lain, panel, atau backup. Ini mencakup PHP, aplikasi, worker, cron, dan deploynya, dan menyala dari awal saat Anda membuka situs. Situs yang sudah terbuka tidak diubah sendiri: nyalakan di tab **Publik**, langsung atau dengan percobaan 7 hari. Batasnya ditulis di panduan, bab Website.
- Kartu **Isolasi** menampilkan apa yang ditolak, dan Anda bisa mengizinkan satu folder atau satu port. Kunci SSH, Keychain, rahasia panel, dan backup tidak pernah bisa diizinkan.
- Pemeriksaan sebelum situs dibuka juga memberi tahu bila situsnya belum terisolasi, atau memakai akun administrator database.
- Di Terminal: `macpanel isolate`, dan `macpanel public on --no-isolate` untuk membuka situs tanpa isolasi.

### Berubah
- Saat situs yang memakai PostgreSQL pertama kali diisolasi, PostgreSQL di Mac ini mulai meminta kata sandi untuk replikasi. Sebelumnya program apa pun di Mac ini bisa menyalin semua isinya. Pengaturan lamanya disimpan.

### Diperbaiki
- **Keamanan: tautan (symlink) di sebuah cabang bisa membuat salinan ujinya menyajikan berkas lain di Mac Anda.** Ini berbahaya bila cabangnya berisi kode jahat dan salinannya punya alamat publik. Sekarang hanya tautan ke folder lain di cabang yang sama yang disajikan.
- **Keamanan: saat memasang paket atau di-build, salinan uji masih bisa membaca berkas lain di folder rumah Anda.** Sekarang yang terbaca hanya cache dan pengaturan pengelola paket.
- `macpanel composer run toko install` dan `update` di Terminal selalu gagal dengan pesan "langkah tidak tersedia".

## 1.14.1 (30 Desember 2026)

### Diperbaiki
- **Keamanan: kode di salinan uji bisa keluar dari kurungannya.** Di salinan situs PHP, kode itu bisa membaca berkas lain milik akun Anda, dan salinan apa pun bisa membuat panel mengosongkan berkas di luar foldernya. Ini berbahaya bila sebuah cabang berisi kode jahat. Pembaruan ini menutupnya dan memulai ulang salinan yang sedang berjalan satu kali.
- **Keamanan: salinan uji bisa membaca kunci SSH dan berkas Keychain Anda saat memasang paket atau di-build.** Sekarang tidak bisa lagi. Karena itu paket privat dengan alamat `git@...` tidak bisa dipasang di salinan uji; pakai token. Deploy situsnya sendiri tidak berubah.

## 1.14.0 (30 Desember 2026)

### Baru
- **Alamat yang menyerang situs publik diblokir otomatis** selama 1 jam, atau 24 jam bila terulang dalam 7 hari. Ini menyala dari awal dan memblokir sesudah 20 tanda serangan dalam 5 menit; Anda bisa memilih 10 atau 50. Daftarnya, sebabnya, dan **Buka blokir** ada di **WAF > Daftar blokir**. Kunjungan lewat `.lab` atau Tailscale dan alamat yang Anda izinkan tidak pernah ikut diblokir.
- **Internet rumah Anda tidak ikut diblokir otomatis.** Tepat sebelum memblokir seseorang, panel menanyakan alamat rumah Anda ke Cloudflare, langsung lewat internet rumah walau proxy panel membawa semua aplikasi. Tanpa serangan, tidak ada yang ditanyakan. Kartunya punya sakelar, dan **Periksa sekarang** menampilkan alamatnya. Dalam mode ketat atau di balik VPN lain, alamatnya tidak bisa diperiksa dan tidak ada yang dikecualikan.
- **Mode darurat** di **WAF > Ringkasan** menutup semua alamat publik sekaligus, dalam dua tingkat: tampilkan halaman perawatan, atau putuskan semuanya. Alamat `.lab` dan Tailscale tetap terbuka. Mode ini langsung berjalan walau ada pekerjaan panjang.
- **WAF > Riwayat** menunjukkan siapa yang diblokir, karena permintaan apa, dan siapa yang mengubah apa. Ponsel Anda mendapat satu pesan saat ada alamat yang diblokir, lalu paling banyak satu ringkasan per jam, tanpa alamat pengunjung.
- **Situs diperiksa sebelum dibuka ke internet**: mode debug, berkas yang tertinggal, WAF, dan kata sandi, dengan jalan keluar untuk tiap temuan.
- **Kata sandi hanya untuk alamat publik.** Lewat `.lab` situsnya tetap terbuka tanpa kata sandi itu. Kata sandinya ikut ke kloning, salinan uji, dan situs hasil pulihan.
- Tombol **Uji** di **WAF > Per situs** menunjukkan serangan mana yang ditolak sebuah situs. Contohnya tidak berbahaya dan tidak pernah sampai ke aplikasi.
- Bila kata sandi administrator database diganti di luar panel, isi yang berlaku di kartu **Query lambat**, atau pakai `macpanel db login`. Panel mencobanya dulu sebelum menyimpan, dan tidak mengubah apa pun di server.

### Berubah
- Alamat sementara yang belum diumumkan Cloudflare tampil sebagai **Menunggu Cloudflare**, dan itu bisa beberapa menit. Batas waktunya baru berjalan sesudah alamatnya terbuka.
- Query lambat membedakan kata sandi yang ditolak dari izin yang kurang. Untuk PostgreSQL, izinnya bisa diberikan dari panel.
- Tab **Publik** di halaman situs punya kartu sendiri untuk memeriksa, membuka, dan mengatur, berurutan. Pengaturan yang berbagi satu kartu, di sini dan di halaman lain, dipisahkan garis.

### Diperbaiki
- Saat kata sandi administrator database diganti, atau MySQL atau MariaDB pindah versi, program lain di Mac ini bisa melihat kata sandi barunya sekejap di daftar proses.
- Pindah versi dan pemulihan MySQL atau MariaDB gagal bila kata sandi administratornya berisi tanda kutip tunggal atau garis miring terbalik.
- Pengunjung yang browsernya menyebut diri `panel-probe` tidak tercatat di log situs.

## 1.13.1 (30 Desember 2026)

### Diperbaiki
- **Garis di bawah tab yang dipilih terpotong, dan pada zoom browser tertentu hilang.** Ini terjadi pada tab filter di halaman Aktivitas, Keamanan, WAF, Docker, Database, dan halaman lain di semua gaya, serta pada tab halaman di gaya Repo, Konsol, Terakota, dan Laut Malam.

## 1.13.0 (30 Desember 2026)

### Baru
- **Pasang aplikasi yang sudah ada.** **Tambah situs** sekarang bisa memasang proyek Go, Next.js, Python, dan Node lain dari folder atau repositori Git. Panel mengenali jenisnya, memasang paketnya, menjalankan build, lalu menjalankan aplikasinya di alamat https. Bila gagal, worker dan situs yang baru dibuat dibersihkan, dan kode Anda tetap ada.
- Isian `.env` diambil dari berkas contoh proyek. Rahasia milik aplikasi bisa dibuatkan nilai acak, dan database baru bisa dibuat sekalian. Migrasi tidak dijalankan sendiri.
- Tab Deploy dan Cabang juga berfungsi untuk aplikasi Node lain, seperti Express dan NestJS. Ada langkah migrasi untuk Django, Alembic, dan Prisma, yang mati sampai Anda mencentangnya.
- Berkas log query lambat MySQL beserta arsipnya bisa dihapus dari **Pengaturan server** di halaman Database.

### Berubah
- **Perintah `lab` berhenti.** Pakai `macpanel`, dengan cara pakai yang sama. Worker dan cron yang masih memanggil `lab` akan gagal; panel menyebut nama dan baris yang perlu diganti.
- Di tab Deploy, langkah build Go, `pip install`, dan **Mulai ulang aplikasi** sekarang tercentang dari awal. Tanpa ketiganya, deploy hanya menarik kode dan aplikasinya tidak berubah.
- **Pengguna** sekarang sebuah tabel: peran, status, 2FA, dan login terakhir ada di kolomnya sendiri. **Kelola** menyebut akibat tiap tindakan sebelum Anda menekannya.
- **Pengaturan** dibagi ke dalam lima tab: Umum, Domain, Notifikasi, Token API, dan Tentang. Tautan lama tetap membuka kartu yang sama.
- WAF: **Daftar blokir**, **Pengunjung terbaru**, dan **Kejadian terbaru** menjadi tabel. Entri baru ditambahkan lewat tombol **Tambah ke daftar**.
- Daftar database menampilkan ukuran di kolomnya sendiri. **Nyala otomatis** Docker menjadi sakelar, dan tombol container sama dengan halaman Aplikasi.
- Menu **Keamanan**, **WAF**, **Pengguna**, dan **Aktivitas** pindah ke grup sendiri di sidebar, **Akses dan keamanan**. Alamat halamannya tidak berubah.
- Sidebar yang diciutkan sekarang hanya berisi ikon, dan nama menunya muncul saat disorot. Tombol **Ciutkan** selalu terlihat, dan menu halaman yang sedang dibuka selalu dibawa ke layar.
- Panduan menjelaskan mengapa pemberitahuan menu bar tidak muncul selama layar dibagikan.

### Diperbaiki
- Sesudah deploy yang gagal dikembalikan, panel sekarang menunggu sampai situsnya menjawab lagi, dan memberi tahu bila tetap tidak menjawab. Dulu pekerjaannya selesai selagi aplikasinya masih dimulai ulang.

### Keamanan
- Berkas `.macpanel.json` dan `mise.toml` yang datang bersama repositori tidak lagi bisa menentukan perintah yang dijalankan panel untuk aplikasi Go, Python, dan Next.js.

## 1.12.0 (30 Desember 2026)

### Baru
- **Query lambat.** Halaman Database menampilkan query yang paling banyak memakan waktu di MariaDB, MySQL, dan PostgreSQL: databasenya, waktu total, berapa kali dijalankan, rata-rata, terlama, dan baris yang dibaca. Query yang membaca jauh lebih banyak daripada yang dikirimnya diberi tanda **Mungkin butuh indeks**.
- Angka dan teks di dalam query diganti `?`, karena bisa berisi data pelanggan. Hanya admin yang bisa melihat daftarnya; lewat API butuh token `full`.
- MySQL sudah mencatat sendiri. Di MariaDB dan PostgreSQL pencatatannya baru menyala setelah Anda menekan tombolnya. PostgreSQL perlu mulai ulang sekali, dan panel menyebut dulu situs yang ikut terputus.
- Di Terminal: `macpanel db slow mariadb`, juga untuk `mysql` dan `pgsql`.

### Berubah
- Tombol **Lihat slow log** diganti kartu **Query lambat**, jadi isi log apa adanya tidak lagi tampil di panel. `macpanel dbcfg slow` menampilkan daftar yang sama. Di API, `GET /api/db/{engine}/slow` menggantikan `GET /api/dbcfg/{engine}/slow`.
- `slow_query_log` MySQL di **Pengaturan server** sekarang sebuah saklar: **Tulis query lambat ke berkas**. Berkasnya memuat data asli orang yang memakai situs Anda, dan panel mengatakannya sebelum Anda menyimpan.
- Pencatatan MariaDB dinyalakan dan dimatikan di kartu **Query lambat**, tanpa mulai ulang. Di Terminal, `macpanel db slow mariadb on` menggantikan `macpanel dbcfg set mariadb slow_query_log=1`.
- Batas waktu query lambat (`long_query_time`) paling kecil sepersepuluh detik. Dengan 0, semua query tercatat dan lognya cepat besar. Pengaturan yang sedang berjalan tidak diubah.

### Diperbaiki
- Sesudah login Cloudflare di **Pengaturan > Domain publik** gagal atau habis waktu, tautan lamanya masih bisa tampil sesaat, padahal sudah tidak berlaku.

### Keamanan
- Log query lambat MariaDB dan MySQL yang sedang dipakai sekarang hanya bisa dibaca akun macOS Anda, sama seperti arsipnya sejak 1.10.0.

## 1.11.1 (30 Desember 2026)

### Diperbaiki
- **Salinan uji untuk situs Go, Python, dan Next.js tidak bisa dibuat.** Pembuatannya berhenti dengan pesan "aplikasi di salinan ini tidak menjawab", karena MacPanel membuka alamat barunya sebelum nginx mengenalnya. Karena sebab yang sama, salinan jenis lain bisa menampilkan peringatan HTTP 0 padahal berfungsi.
- Dua aplikasi yang dipasang bersamaan bisa mendapat port yang sama. Salah satunya lalu tidak berjalan, dan alamatnya menampilkan aplikasi yang lain. Ini juga terjadi di versi-versi sebelumnya.

## 1.11.0 (30 Desember 2026)

### Baru
- **Salinan uji per cabang Git.** Tab **Cabang** di halaman situs menjalankan sebuah cabang di alamatnya sendiri, dengan folder dan database terpisah, supaya Anda bisa mencobanya sebelum digabung. Situs aslinya tidak berubah. Berlaku untuk Laravel, WordPress, PHP lain, situs statis, Go, Python, dan Next.js.
- Salinan bisa dimulai dengan isi database yang sekarang atau kosong.
- **Push memperbarui salinan yang sudah ada**, lewat webhook yang sama dengan situsnya. Push ke cabang lain, pull request, dan fork tidak pernah membuat salinan baru.
- Email, pembayaran, dan jadwal mati di setiap salinan, dan aplikasinya tidak bisa menghubungi internet. Admin bisa menyalakan sambungan keluar selama 1 jam, 8 jam, atau sampai dimatikan.
- Pembaruan yang gagal mengembalikan kode dan database salinan ke versi sebelumnya.
- Operator bisa membuat, memperbarui, dan menghapus salinan dari situs yang ia kelola.
- Peringatan menyebut salinan yang gagal diperbarui dan yang 14 hari tidak dipakai. Salinan tidak pernah dihapus sendiri.
- Di Terminal: `macpanel preview`.

### Berubah
- Menghapus situs ikut menghapus salinan ujinya. Dialognya menyebutkan satu per satu.
- Daftar situs menandai salinan dengan **Salinan** dan punya saringan untuk menampilkannya saja.

### Batasan
- Situs Apache dan situs dengan lebih dari satu database belum bisa punya salinan. Database di server lain atau yang lebih dari 4 GB tidak disalin: salinannya dimulai kosong.
- Paling banyak 5 salinan per situs dan 10 per Mac. Salinan tidak ikut backup.

## 1.10.1 (30 Desember 2026)

### Berubah
- **Kloning tidak lagi membawa kunci layanan luar yang aktif.** Kunci email, pembayaran, penyimpanan awan, SMS, WhatsApp, dan pesan dorong dikosongkan di `.env` salinan, juga di berkas seperti `.env.production`. Sebelumnya, mencoba salinan bisa mengirim email atau menagih pelanggan sungguhan. `APP_KEY`, pengaturan biasa, dan email yang menuju Mac ini tidak berubah.
- Dialog kloning menyebutkan ini sebelum Anda menekan tombolnya. Hasilnya menampilkan nama kunci yang dikosongkan dan nama kunci yang perlu Anda periksa sendiri, dengan tautan ke tab **.env** salinan.
- Jadwal di dalam database MariaDB dan MySQL (EVENT) dibuat mati di salinan.

### Diperbaiki
- Tab **Log** dan **Trafik** serta catatan ketersediaan sebuah situs tetap bisa dibuka saat situsnya dijeda. Sebelumnya panel menjawab bahwa situsnya tidak ada.

### Batasan
- Plugin email dan pembayaran WordPress masih aktif di salinan, karena kuncinya ada di database. Panel memperingatkannya, dan panduan Website memuat langkah untuk mematikannya.
- Salinan yang dibuat sebelum versi ini tidak diubah. Bila masih Anda pakai, kosongkan sendiri kuncinya di tab **.env**.

## 1.10.0 (29 Desember 2026)

### Baru
- **MacPanel di menu bar.** Ikon kecil di kanan atas layar Mac menunjukkan apakah semuanya berjalan, tanpa membuka browser. Menunya berisi peringatan, situs Anda, pembaruan MacPanel, memori, disk, dan backup terakhir, dan tiap baris membuka halamannya di panel.
- Bila panel tidak menjawab, menunya menawarkan **Jalankan ulang MacPanel**, log, dan panduan pemecahan masalah. Menu ini tidak bisa menyalakan atau mematikan layanan dan situs.
- **Pemberitahuan di Mac ini**, mati sampai Anda menyalakannya di menu: satu pesan saat masalah muncul dan satu saat pulih.
- Pemasangan baru sudah membawa ikonnya; `./install.sh --no-menubar` melewatinya. Bila MacPanel sudah terpasang, halaman Ringkasan menawarkannya satu kali, dan tidak ada yang dipasang sampai Anda menekan **Pasang**. Sesudah itu tombol untuk memasang dan menghapusnya ada di halaman Aplikasi.
- **Perintah `macpanel`.** Tanpa kata di belakangnya, perintah ini menampilkan versi, apakah panel berjalan, dan masalah yang ada. `macpanel open` membuka panel, `macpanel restart` menjalankannya ulang, dan `macpanel logs` menampilkan lognya.
- `macpanel update` menampilkan versi baru, bertanya, lalu memasangnya dengan cara yang sama seperti tombol di panel. `--check` hanya memeriksa dan `--yes` tidak bertanya.
- Di Terminal: `macpanel app install menubar` dan `macpanel app remove menubar`.

### Berubah
- `macpanel` sekarang menjadi nama perintah yang sebelumnya bernama `lab`. Semua perintah berjalan dengan kedua nama, misalnya `macpanel site list`. `lab` dihapus di versi 1.13.0, dan pemberitahuannya tampil saat Anda mengetiknya.
- Teks bantuan dan pesan galat menyebut nama perintah yang Anda ketik.
- `lab` tanpa kata di belakangnya menampilkan keadaan panel, bukan galat.
- `macpanel uninstall` menghapus aplikasi menu bar bersama panelnya.
- Panel, pesannya, panduan, dan layanan di latar belakang memakai nama baru. Pembaruan memindahkan layanannya satu per satu. Layanan yang tidak jalan dengan nama baru kembali ke pengaturan lamanya dan tetap berjalan, dan yang Anda matikan tetap mati.
- **Worker yang masih memanggil `lab`.** Halaman Worker dan cron menyebut worker dan cron Anda yang memakai nama lama, lengkap dengan barisnya. MacPanel tidak pernah mengubahnya sendiri.

### Keamanan
- Log query lambat MariaDB dan MySQL kini hanya untuk admin dan token `full`. Sebelumnya akun hanya-baca dan token `read` juga bisa membukanya, padahal isinya query lengkap beserta nilainya. Arsip lognya hanya bisa dibaca akun macOS Anda.
- Ikon itu membaca datanya dari soket yang hanya bisa dibuka oleh akun macOS Anda. Soketnya hanya bisa dibaca, dan tidak memuat kata sandi, token, atau isi `.env`. `SECURITY.md` menyebut apa saja isinya.
- Aplikasi menu bar ikut di dalam paket rilis. Versi dan tanda tangannya diperiksa sebelum dipakai, dan aplikasi lain bernama MacPanel di folder Applications Anda tidak pernah ditimpa.

## 1.9.1 (29 Desember 2026)

### Baru
- **Selalu pakai https.** Tab Publik setiap situs punya saklar ini, dan saklarnya menyala untuk semua situs. Bila dimatikan, `http://` juga diizinkan, untuk alat yang tidak bisa memakai https; panel menjelaskan dulu akibatnya dan meminta kata sandi Anda. Di Terminal: `lab public https`.

### Diperbaiki
- Aplikasi yang menerima terusan dari sebuah situs sekarang diberi tahu bahwa pengunjungnya memakai https saat situs dibuka lewat alamat publiknya. Sebagian aplikasi ini diberi tahu http, sehingga bisa membuat tautan yang diawali `http://`.
- Tab **Log** sebuah situs menyebut belum ada log akses sampai pengaturannya disimpan di panel, padahal kunjungannya tercatat. Sekarang kunjungan tampil di semua situs, tanpa pemeriksaan dari panel sendiri. Kunjungan dan error di alamat publiknya juga ikut tampil.

### Keamanan
- Situs yang terbuka ke internet di alamat tetap bisa dibuka lewat `http://`. Kata sandi yang diketik di sana tidak terenkripsi dari pengunjung sampai ke Cloudflare. Pengunjung itu sekarang dialihkan ke `https://` dengan alamat yang sama, sebelum situs atau halaman kata sandinya tampil. Situs yang sudah terbuka ikut mendapatkannya saat pembaruan; alamatnya tidak berganti.

## 1.9.0 (29 Desember 2026)

### Baru
- **Pasang dengan satu baris.** Di Mac dengan Apple Silicon, tempel `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/RafinityDigital/macpanel/stable/get.sh)"` di Terminal. Baris itu memeriksa Mac, menawarkan memasang Homebrew bila belum ada, mengunduh MacPanel, lalu menjalankan pemasangnya. Pemasang menampilkan rencana dan bertanya dulu sebelum memasang apa pun.
- **Panelnya sudah siap pakai.** Rilis diunduh dari halamannya di GitHub, tidak lagi dirakit di Mac Anda, jadi Go, Node, dan pnpm tidak diperlukan. `./install.sh --build` tetap merakitnya di sana.
- Setiap paket memuat lisensi semua isinya di `THIRD-PARTY.txt`.

### Berubah
- **Perbarui MacPanel** juga memakai versi siap pakai, mulai dari pembaruan pertama sesudah versi ini. Bila belum ada di halaman rilis atau unduhannya gagal, versi baru dirakit di Mac Anda kalau Go, Node, dan pnpm terpasang. Kalau tidak, pembaruan berhenti dan meminta Anda mencoba lagi beberapa menit kemudian. Panel yang sekarang tidak diubah.
- Pembaruan perlu ruang kosong 1 GB, sebelumnya 3 GB, kecuali bila harus dirakit di Mac Anda.
- `./install.sh --dry-run` menyebut asal panelnya: diunduh atau dirakit di sini.
- Langkah deploy atau worker yang butuh Node, npm, pnpm, atau Go sekarang menyebut bahwa alat itu belum terpasang dan di mana memasangnya. Pemasangan baru tidak lagi membawanya; pasang di halaman Runtime atau dengan `lab setup stack`.

### Diperbaiki
- Tabel di Dokumentasi, dan di jendela yang menampilkan isi backup atau isi folder, terpotong di sisi kiri: teksnya menempel di tepi baris yang disorot, dan jendela isi backup bisa bergeser ke samping. Tabel di Dokumentasi sekarang juga berjarak dari judul di atasnya.
- Pengaturan > Domain publik: tekanan pertama pada tombol login Cloudflare bisa menyebut tidak ada tautan login, padahal tekanan kedua berhasil. Panel sekarang menunggu sampai macOS menjalankan proses loginnya.
- Berkas log domain publik sekarang hanya bisa dibaca oleh Anda, seperti berkas lain di folder itu. Foldernya sendiri memang sudah tertutup bagi yang lain.
- Tab **.env** pada situs yang hanya meneruskan ke layanan lain menampilkan galat dan tombol yang tidak pernah berhasil. Sekarang tab itu menjelaskan bahwa situsnya tidak punya `.env` di panel. Situs sistem tidak punya tab ini, dan `.env` proyek Go, Python, dan Next.js yang dibuat di panel sekarang bisa dibuka.
- Sistem > DNS bisa menyebut DNS terenkripsi tidak menjawab, padahal hanya satu pertanyaan yang terlambat. Panel sekarang bertanya sekali lagi dulu.
- Keamanan > Perangkat yang boleh membuka panel: Mac tanpa Tailscale menampilkan galat yang meminta Anda menunggu. Sekarang dijelaskan bahwa panel hanya bisa dibuka dari Mac itu.

### Keamanan
- Sebelum panel yang diunduh dipakai, checksum, isi, commit, dan versinya diperiksa. Paket yang tidak lolos tidak pernah dipakai, dan tidak diganti diam-diam dengan merakit sendiri. `SECURITY.md` menyebut apa yang tidak dibuktikan oleh pemeriksaan ini.

## 1.8.0 (29 Desember 2026)

### Baru
- **Alamat publik tetap.** Situs sekarang bisa dibuka di nama pada domain Anda sendiri, misalnya `https://shop.example.com`. Alamatnya tidak berganti, tidak punya batas waktu, dan menyala lagi setelah Mac dimulai ulang. Alamat sementara yang acak tetap ada: di tab Publik setiap situs, Anda bisa memilih salah satunya. Domainnya harus memakai Cloudflare, dan paket gratisnya cukup.
- **Pengaturan > Domain publik.** Domain diatur satu kali untuk semua situs. Kartunya menunjukkan satu langkah berikutnya, juga bila domain belum di Cloudflare, dan menampilkan situs mana saja yang terbuka.
- **Alamat untuk webhook GitHub.** Satu saklar membuat GitHub bisa menjangkau penerima webhook, tanpa membuka bagian panel yang lain, sehingga push bisa langsung menjalankan deploy. Tab Deploy setiap situs menampilkan alamat lengkapnya, siap disalin.
- MacPanel tidak pernah mengubah catatan DNS yang sudah ada. Yang dihapus hanya catatan yang dibuatnya sendiri. Bila Cloudflare tidak mengizinkan sebuah catatan dihapus, namanya ditampilkan supaya Anda bisa menghapusnya sendiri.
- Di Terminal: `lab public domain status`, `lab public domain set`, `lab public domain login`, `lab public domain remove`, `lab public fixed`, dan `lab public hook`.
- **Halaman Pembaruan punya tab baru, Versi MacPanel.** Isinya versi sekarang, kapan versi itu dipasang di Mac ini, dan apakah ada yang lebih baru. **Yang baru** bisa dibaca di sana sebelum memasang. Bila beberapa versi terlewat, perubahan semuanya ditampilkan.
- **Riwayat versi** berisi semua versi, perubahannya, dan kapan dipasang di Mac ini, juga lewat Terminal. Pembaruan yang gagal atau terputus ikut tercatat. Pemasangan lama diambil dari log panel bila masih ada, jadi bisa tidak lengkap.
- Catatan rilis kini ada dalam bahasa Indonesia dan Inggris. Versi yang baru punya satu bahasa menyebutkannya.
- Setelah pembaruan, tab Tersedia menampilkan tautan **Lihat yang baru** sampai Anda membuka atau menutupnya, paling lama 7 hari.
- API: `GET /api/updates/versions?lang=` (id atau en). Di Terminal, `lab update panel --notes` mencetak catatan versi terbaru yang sudah diambil, tanpa internet.

### Berubah
- Situs yang dijeda tetap memiliki alamat tetapnya. Pengunjung melihat halaman 404 sampai situsnya aktif lagi. Alamat sementara tetap ditutup.
- Ringkasan mingguan menghitung situs dengan alamat tetap sebagai situs yang terbuka ke internet, kecuali selama dijeda.
- Dialog pembaruan MacPanel menampilkan isi pembaruannya. Tautan ke GitHub tetap ada.
- Pengaturan > Tentang MacPanel: nomor versi membuka tab baru itu, dan **Periksa pembaruan** membuka daftar pembaruan.
- `lab uninstall` memutuskan domain lebih dulu: alamat tetap, catatan DNS-nya, tunnel, dan kredensialnya.

### Diperbaiki
- Dua situs yang dibuka ke internet pada saat yang sama bisa mendapat port internal yang sama.

### Keamanan
- Hanya admin di browser yang bisa mengatur domain, login ke Cloudflare, atau membuka alamat tetap, dan harus mengonfirmasi dengan kata sandi. Token API dan `panelctl mcp` tidak bisa melakukannya.
- Tautan login Cloudflare hanya ditampilkan kepada admin. Tautan itu tidak pernah disimpan di pekerjaan atau di Aktivitas.

## 1.7.0 (29 Desember 2026)

### Baru
- **Agen AI bisa memakai panel.** `panelctl mcp` adalah server MCP lewat stdin dan stdout untuk agen seperti Claude Code dan Hermes, di Mac ini atau dari komputer lain lewat SSH. Perintah ini memakai token API yang sudah Anda punya dan tidak membuka port. Token `read` memberi 14 alat yang hanya membaca. Token `operate` menambah alat untuk membuat situs, database, dan dump, serta menyalakan layanan. Token `full` menambah alat untuk menjeda dan men-deploy situs, menghentikan layanan, menjalankan backup, dan membaca keluaran worker dan cron. Aksi yang menghentikan sesuatu wajib mengulang nama targetnya. Tidak ada alat untuk menghapus, memulihkan, memasang pembaruan, mengubah firewall, akses, atau WAF, membuka situs ke publik, atau menampilkan berkas `.env` dan kredensial.
- Pengaturan > Token API punya bagian "Sambungkan agen AI", berisi perintah untuk Claude Code dan konfigurasi untuk agen lain. Panduan menjelaskan seberapa besar kepercayaan yang diberikan kepada agen di tiap tingkat token.
- **Ketersediaan tiap situs.** Panel memeriksa tiap situs sekali semenit dan menyimpan hasilnya 90 hari. Tab Umum sebuah situs punya kartu baru **Ketersediaan** berisi persentasenya, rata-rata waktu jawab, satu batang per hari (per jam untuk 24 jam terakhir), dan gangguan terakhir beserta waktu, lama, dan sebabnya. "Mati" artinya sama dengan di daftar situs dan di Peringatan. Gangguan dimulai setelah dua pemeriksaan berturut-turut gagal. Waktu saat Mac atau panel mati, atau saat situs dijeda, dalam perawatan, atau menunggu Docker yang dihentikan, tampil sebagai "tidak tercatat" dan tidak dihitung sebagai hidup maupun mati.
- Ringkasan mingguan di ponsel menyebut jumlah gangguan situs dan gangguan yang terlama, hanya pada minggu yang ada gangguannya.
- API: `GET /api/sites/{name}/uptime?days=` (1, 7, 30, atau 90) untuk satu situs dan `GET /api/uptime?days=` untuk semua situs yang boleh dilihat akun itu.

### Berubah
- **Pembaruan** langsung terbuka dengan hasil pemeriksaan terakhir dan jamnya. Bila hasil itu lebih dari 30 menit, atau paketnya baru saja berubah, pemeriksaan baru berjalan di latar belakang. Daftarnya lalu berganti sendiri, tanpa mengganggu dialog, pencarian, atau filter yang sedang Anda pakai. Semua halaman dan perangkat yang terbuka berbagi satu pemeriksaan. **Sistem > Paket** bekerja dengan cara yang sama.
- Pembaruan: hasil terakhir tetap ada setelah panel dimulai ulang. Hasil itu dibuang bila versi MacPanel sudah berubah.
- Pembaruan: paket yang baru dipasang langsung keluar dari daftar, juga bila Homebrew memperbaruinya bersama paket lain. Paket yang keadaannya belum pasti, misalnya karena kuncinya baru dibuka, baru bisa dipasang setelah pemeriksaan berikutnya. Apa saja yang diubah sebuah pembaruan tetap dihitung ulang setiap kali Anda menekan tombolnya.
- Pembaruan: bila pemeriksaan gagal, atau satu sumber tidak bisa dijangkau, pembaruan yang terakhir diketahui tetap ada di daftar, dan halamannya memberi tahu Anda.
- Panduan menjelaskan cara menjangkau Mac dengan FileVault setelah dimulai ulang: di macOS 26 ke atas, disknya bisa dibuka lewat SSH dari jaringan rumah. Panduan juga menyebut apa yang perlu disiapkan selagi Anda masih di dekat Mac.

### Diperbaiki
- WAF: halamannya dulu tidak terbuka, dan `lab waf status` berhenti dengan galat, bila berkas pengaturannya berupa JSON yang sah tetapi salah satu nilainya berjenis keliru. Sekarang bagian yang benar tetap dipakai, bagian yang salah dikosongkan, salinan berkasnya disimpan, dan halamannya menampilkan peringatan tentang pengaturan yang rusak.
- WAF: isian yang rusak di pengaturan dulu bisa berubah menjadi sesuatu yang tidak diminta siapa pun. Sebuah angka atau daftar menjadi nama browser yang diblokir, dan isian dengan daftar situs yang salah bisa berlaku untuk semua situs. Isian seperti itu sekarang dilewati dan dilaporkan.
- Mode perawatan dan halaman galat buatan sendiri di semua situs dulu tampak mati di panel bila satu nilai di berkas pengaturan WAF berjenis keliru.
- `panelctl` dulu menampilkan token di pesan galatnya bila berkas token punya baris kedua. Sekarang ia menolak apa pun yang tidak tampak seperti token MacPanel, tanpa menampilkannya.

## 1.6.3 (29 Desember 2026)

### Berubah
- Pembaruan: beberapa pembaruan berurutan sekarang cukup dengan satu backup. Backup lengkap dari satu jam terakhir dipakai lagi, dan log pekerjaannya menyebut backup yang mana. Pembaruan yang menyentuh database tetap membuat backup baru setiap kali.
- Backup: yang dibuat sebelum pembaruan berlabel "Sebelum pembaruan" dan dihitung terpisah. Dua yang terbaru disimpan, jadi backup terjadwal dan backup manual Anda tidak lagi tergeser. Backup yang dibuat sebelum versi ini dihitung sebagai backup biasa.
- Backup: backup yang dibuat sebelum pembaruan tidak lagi menggantikan backup terjadwal. Bila hanya backup terjadwal yang terlambat, peringatannya menyebutkan itu.

### Diperbaiki
- Halaman situs yang dijeda tidak lagi menampilkan nomor permintaan. Kunjungan ke situs yang dijeda tidak dicatat, jadi nomor itu tidak akan pernah ditemukan di halaman WAF. Halaman galat lain tetap menampilkannya.

## 1.6.2 (29 Desember 2026)

### Diperbaiki
- Peringatan: di riwayat lonceng, peringatan yang masih aktif sekarang membuka halamannya saat diklik, sama seperti di daftarnya.

## 1.6.1 (28 Desember 2026)

### Berubah
- WAF: **Mati** sekarang hanya mematikan aturan terhadap serangan. Di situs seperti itu, daftar blokir tetap berlaku dan kunjungannya tetap dihitung di Analitik. Sebelumnya keduanya ikut berhenti. Batas per pengunjung dan batas login tetap mati, seperti sebelumnya.
- WAF: satu alamat IP, browser, halaman, atau negara bisa punya satu keputusan untuk semua situs dan satu lagi untuk situs tertentu, misalnya diblokir di semua situs tetapi diizinkan di satu situs. Di situs itu, keputusan untuk situs tertentu yang menang. Tiap keputusan punya baris sendiri, dan menghapus yang satu tidak menghapus yang lain. Di Terminal dan API, keputusan untuk situs tertentu sekarang dihapus dengan menyebut nama situsnya.
- WAF: tab "Blokir" sekarang bernama "Daftar blokir", dan tab "Per situs" menjelaskan arti Catat saja, Blokir, dan Mati.
- **Akun hanya-baca**: tombol dan isian yang mengubah sesuatu sekarang terlihat tetapi tidak bisa dipakai, di semua halaman. Sebelumnya sebagian disembunyikan dan sebagian lain baru gagal setelah diklik. Mencari, menyaring, membuka, menyalin, dan mengatur akun sendiri tetap bisa seperti sebelumnya.
- Ringkasan: keadaan server tampil paling atas, dan kartu "Mulai di sini" ada di bawahnya.
- Aplikasi Docker, pembaruan, disk, dan saran Laravel: tombol di dalam daftar memakai gaya biasa. Warna utama hanya dipakai untuk satu aksi utama di sebuah kartu atau dialog.
- Teks di panel memakai "Tailscale" atau "perangkat di Tailscale Anda", bukan lagi "tailnet". Nama perintah dan berkas tidak berubah.
- Bahasa Inggris: tab "Package holes" sekarang bernama "Package security".

### Diperbaiki
- WAF: bila berkas pengaturannya rusak, halaman WAF mengatakannya dan menyebut nama salinan yang disimpan. Sebelumnya daftarnya kosong tanpa keterangan.
- Tablet: label pendek seperti "Belum terpasang" dan "Gagal (kode 1)" tidak lagi terpecah menjadi dua baris.
- Judul daftar yang kosong tidak lagi diakhiri titik, dan log aktivitas menulis "kata sandi" seperti bagian lain di panel.

## 1.6.0 (28 Desember 2026)

### Baru
- **Halaman galat yang jelas**: bila nginx menolak pengunjung atau sebuah aplikasi tidak menjawab, tampil halaman penjelasan yang mudah dibaca, bukan sekadar "403 Forbidden". Bahasanya Indonesia atau Inggris, warnanya terang atau gelap. Di perangkat Anda sendiri, halaman itu juga menyebut sebabnya dan memuat tautan ke panel. Halaman galat dari aplikasi Anda tidak diganti.
- **Nomor permintaan**: ada di tiap halaman galat. Cari nomor itu di halaman WAF untuk mengetahui mengapa seorang pengunjung ditolak.
- **Mode perawatan** per situs: pengunjung melihat "sedang dalam perawatan" dengan teks Anda sendiri, sedangkan perangkat Anda tetap bisa membuka situsnya.
- **Halaman galat buatan sendiri** untuk 403, 404, 502, dan 503, per situs.
- **Situs yang dijeda** menampilkan halaman yang menyebut bahwa situsnya dijeda, bukan galat sambungan di browser.

### Berubah
- Halaman contoh di situs baru memakai tampilan yang sama.
- Selama MacPanel dimulai ulang, alamatnya menampilkan halaman yang memuat ulang sendiri.
- `error_page` di konfigurasi sebuah situs harus ditulis sebelum `include` berkas `tailnet_only.conf`. Di situs yang sudah ada, pembaruan ini mengatur urutannya.

### Diperbaiki
- Backup: umur di "Hapus yang lebih tua dari" dulu bisa diubah selagi backup lama sedang dihitung. Pertanyaannya lalu menyebut angka yang pertama, dan yang terhapus lebih banyak daripada yang disebut.
- WAF: catatan seperti "token: bocor" pada sebuah blokir dulu membuat halaman WAF gagal dimuat. Mengeluarkan sebuah alamat dari daftar untuk satu situs ikut membukanya di semua situs lain. Blokir untuk alamat halaman yang memuat spasi atau karakter khusus lain tidak pernah bekerja.
- WAF: berkas pengaturan yang tidak bisa dibaca sekarang disimpan salinannya, bukan diganti tanpa pemberitahuan. Disk yang penuh juga tidak lagi meninggalkan perubahan setengah jadi.
- Satu situs yang daftar aksesnya disertakan dengan cara yang tidak biasa dulu menghalangi pemasangan WAF dan statistik di semua situs.
- Analitik: situs yang sudah dihapus dulu muncul lagi di angkanya, dan situs baru dengan nama yang sama menampilkan kunjungan situs lama. Kunjungan yang datang selagi log dipangkas tidak dihitung. "Halaman dibuka" naik ribuan persen setelah pembaruan ke 1.5.
- Analitik: log kunjungan dulu dipangkas menjadi lima berkas, juga bila yang dipilih 14 atau 30 hari.
- Analitik dulu tidak menjelaskan mengapa browser, perangkat, dan asal pengunjung hari ini kosong pada hari pembaruan dipasang.
- Satu proyek yang celah paketnya tidak bisa diperiksa dulu membuat panel memeriksa semua proyek tiap 6 jam.
- Halaman Backup dulu menyebut aplikasi Docker yang tidak ikut sebagai `docker:<name>` dan mengarahkan Anda ke halaman Aplikasi. Sekarang halaman itu menampilkan nama aplikasinya dan menautkan ke halaman Docker, tempat menyalakannya.
- Login: setelah kata sandi, kursor langsung berada di kolom kode.
- Ponsel dan tablet: tautan dan kotak centang yang terlalu kecil untuk diketuk, serta tanggal dan angka yang saling menempel atau keluar dari kartunya di lebar 320 px.
- Beberapa teks dulu menyebut halaman atau tombol yang tidak ada, misalnya "Tugas" untuk Worker dan cron, dan di bahasa Inggris "Open Backup" untuk Backups dan "Log out" untuk Sign out. Menjeda situs disebut "Nonaktifkan situs" di daftar pekerjaan.
- Panduan dulu tidak memuat Analitik dan WAF di peta menu, dan tidak menjelaskan cara mencari sebab halaman 403 atau 503.
- Satu backup yang gagal dulu membuat pembaruan otomatis melaporkan bahwa tidak ada backup terbaru, padahal backup sebelumnya baik.
- Tautan dari Analitik ke sebuah situs dulu membuka tab Umum, bukan tab Trafik.

## 1.5.0 (28 Desember 2026)

### Baru
- **Analitik**: halaman dibuka, pengunjung, asal, negara, browser, perangkat, bot, galat, dan permintaan terbaru. Tersedia untuk semua situs di satu halaman dan untuk tiap situs di tab Trafik, dari hari ini sampai 1 tahun. Dihitung dari log nginx di Mac Anda, tanpa skrip di situs Anda.
- **Ringkasan WAF**: grafik yang ditolak dan yang dicatat, menurut jenis, situs, IP, negara, dan halaman yang paling sering dicoba.
- **Blokir lebih dari sekadar alamat IP**: juga menurut nama browser (user agent), alamat halaman, atau negara. Untuk negara, Anda juga bisa menentukan bahwa hanya negara tertentu yang boleh masuk.
- **Blokir di situs tertentu**: tiap baris berlaku untuk semua situs atau hanya untuk situs yang Anda pilih.
- **Masa simpan log kunjungan** bisa diatur, dan log satu situs atau semua situs bisa dihapus, di halaman Analitik.

### Berubah
- Halaman WAF dibagi menjadi tab: Ringkasan, Blokir, dan Per situs.
- Rentang "24 jam" sekarang menjadi "Hari ini", dihitung sejak tengah malam.
- Log akses nginx disimpan 7 hari secara bawaan; sebelumnya hanya dipangkas menurut ukuran. Baris yang lebih lama dihapus setelah pembaruan ini. Pilih 14 atau 30 hari di halaman Analitik bila Anda membutuhkannya lebih lama.

### Diperbaiki
- Kunjungan dulu bisa terhitung dua kali bila dua halaman panel memintanya pada saat yang sama.

## 1.4.0 (28 Desember 2026)

### Baru
- **Celah paket**: tiap minggu, halaman Pembaruan mencocokkan paket composer, npm, dan pnpm di proyek Anda dengan celah keamanan yang sudah diumumkan. Halaman itu menyebut versi yang menutup celahnya, memisahkan paket untuk pengembangan, dan memunculkan peringatan untuk celah kritis yang ikut ke server. Proyek hanya dibaca, tidak pernah diubah.
- **Masa dukungan**: halaman Pembaruan menyebut sampai kapan versi PHP, Node, Python, Go, database, Redis, dan Laravel Anda mendapat perbaikan keamanan, dan apa yang memakainya. Peringatan muncul 30 hari sebelum dukungan sebuah versi yang dipakai berakhir.
- **Bandingkan dengan contoh**: tab .env sebuah situs menampilkan pengaturan yang ada di `.env.example` tetapi tidak ada atau kosong di `.env`, dan pengaturan yang tertulis dua kali. Hanya namanya yang ditampilkan, tidak pernah nilainya.
- **Ringkasan mingguan**: satu pesan seminggu ke ponsel Anda tentang peringatan, backup, situs, ruang disk, dan pembaruan, juga saat semuanya baik. Bawaannya mati; nyalakan di Pengaturan.
- **Akses publik tanpa batas waktu**: situs bisa tetap terbuka ke internet sampai Anda mematikannya. Setelah Mac dimulai ulang, aksesnya menyala lagi sendiri, dan panel memberi tahu alamat barunya.
- **Ubah batas waktu akses publik** selagi situs terbuka. Alamatnya tetap sama.
- **Pengunjung terbaru di halaman WAF**: alamat yang benar-benar membuka situs Anda, dengan tombol untuk memblokir satu alamat atau rentangnya. Di tiap alamat yang diblokir tertulis berapa permintaan yang sudah ditolak, atau bahwa alamat itu belum pernah terlihat.

### Berubah
- Halaman Pembaruan dibagi menjadi tab: Tersedia, Celah paket, dan Masa dukungan.

### Diperbaiki
- Situs yang punya daftar akses sendiri di nginx dulu tidak dijaga WAF: alamat yang diblokir tetap bisa membukanya, dan kunjungannya tidak dihitung. Pembaruan ini menambahkan baris yang kurang ke situs-situs itu.

## 1.3.1 (28 Desember 2026)

### Diperbaiki
- Situs yang dibatasi hanya untuk perangkat Anda sendiri dulu menjawab semua pengunjung dengan "403" saat dibuka ke internet lewat tunnel. Daftar alamat seperti itu sekarang tidak dipakai di sana, seperti yang sudah berlaku untuk daftar tailnet. Aturan yang menutup sebagian situs tetap berlaku.

## 1.3.0 (28 Desember 2026)

### Baru
- **Uji pulih**: tiap minggu, sebuah backup dipulihkan sungguhan ke tempat sementara di Mac. Berkas, database, dan tabelnya dihitung, lalu salinannya dibuang. Halaman Backup menyebut kapan uji itu terakhir berhasil, dan peringatan muncul bila uji itu gagal.
- **Folder tambahan di backup**: pilih folder lain di folder rumah Anda, misalnya dokumen, supaya ikut di setiap backup.
- **Commit belum terkirim**: halaman Backup menampilkan repo git yang punya commit, perubahan, atau stash yang hanya ada di Mac ini, dan peringatan muncul setelah seminggu.
- **Isi sebuah folder**: klik folder di Sistem, Ruang disk untuk melihat ukuran tiap bagiannya dan kapan terakhir dipakai.
- **Job Laravel yang gagal**: situs Laravel punya tab Antrean berisi job yang gagal, alasannya, tombol untuk mencobanya lagi, dan error terakhir dari log aplikasinya.
- **Pembaruan macOS** tampil di halaman Pembaruan. Panel hanya memberi tahu; Anda memasangnya di Pengaturan Sistem.
- Panel punya ikon sendiri dan terbuka seperti aplikasi bila Anda menambahkannya ke Layar Utama iPhone.

### Berubah
- Halaman Backup dibagi menjadi tab: Status, Isi dan jadwal, Bersihkan, dan Repo git.

### Diperbaiki
- Memulihkan semua database PostgreSQL ke Mac baru dulu berhenti di tengah jalan bila akun `dev` di Mac lama bukan superuser. MySQL juga begitu bila Mac lama hanya punya satu dari dua akun root.
- Kata sandi di dalam sebuah alamat, misalnya `mysql://user:password@host`, sekarang disamarkan di log dan keluaran pekerjaan.
- Daftar proses dulu bisa gagal dimuat bila sebuah baris perintah berakhir dengan sesuatu yang tampak seperti kata sandi atau token.
- Pesan yang diawali nama seperti macOS tidak lagi mendapat huruf besar di depannya ("MacOS").

## 1.2.0 (28 Desember 2026)

### Baru
- Tiga gaya di Pengaturan, Tampilan, masing-masing berdasarkan sistem desain sumber terbuka: **Konsol** (Kumo dari Cloudflare), **Repo** (Primer dari GitHub), dan **Mainframe** (Carbon dari IBM).

### Berubah
- Gaya Kertas Teknis, Bengkel, Ruang Mesin, dan Kaca Dingin sudah tidak ada. Perangkat yang memakai salah satunya sekarang menampilkan Studio.
- Pesan tentang pembaruan yang ditahan memakai istilah **versi dikunci**, seperti tombol di halaman Pembaruan, bukan "pinned" dari Homebrew.

### Diperbaiki
- Dengan warna aksen sendiri, garis di bawah tab yang sedang dibuka bisa hampir tidak terlihat. Sekarang garis itu mengikuti latar di semua gaya.
- Di tablet kecil, tabel aplikasi Docker serta tabel Worker dan cron tidak perlu lagi digeser ke samping.
- Di halaman Aplikasi, kolom sekarang mulai di tempat yang sama di tiap kartu, dan panah penggeser tab sejajar dengan tabnya.
- Di halaman WAF, dua kolom ringkasan tidak lagi berimpitan.
- Di bahasa Inggris, keterangan tiga ekstensi PHP dulu masih berbahasa Indonesia.
- Menghentikan pemasangan tepat saat langkah baru dimulai bisa meninggalkan folder proyek setengah jadi. Pembersihannya sekarang menunggu langkah itu.

## 1.1.1 (27 Desember 2026)

### Berubah
- Di halaman Pembaruan, **Pin** sekarang bernama **Kunci versi**. Letaknya di sebelah status paket, bukan lagi di sebelah tombol Upgrade, dan ada keterangan kapan Anda tidak membutuhkannya.

## 1.1.0 (27 Desember 2026)

### Baru
- **Aplikasi Docker diperbarui dari halaman Pembaruan.** Rilis baru dari aplikasi katalog yang terpasang, misalnya ScopeWeaver, tampil di sana. Datanya disalin dulu, dan versi lama kembali beserta datanya bila versi baru tidak menyala.

### Berubah
- Versi baru MacPanel sekarang punya kartu sendiri di bagian atas halaman Pembaruan, dan dialognya lebih mudah dibaca.

## 1.0.0 (27 Desember 2026)

Perbarui dari halaman Pembaruan dengan tombol **Perbarui MacPanel**. Dari 0.3.1 atau yang lebih lama, pakai Terminal sekali lagi: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

### Baru
- **Riwayat worker dan cron**: kapan masing-masing berjalan, berapa lama, dan keluarannya bila gagal.
- **Statistik per situs**: kunjungan, pengunjung, waktu jawab, galat, serta halaman yang paling lambat dan yang gagal, selama 24 jam, 7 hari, atau 30 hari.
- **WAF ringan**: lihat pemindai dan serangan ke situs Anda, blokir atau izinkan alamat IP, dan batasi laju permintaan tiap pengunjung serta percobaan di formulir login. WAF hanya mencatat sampai Anda memilih untuk memblokir, per situs.
- **Deploy yang gagal dikembalikan sendiri ke versi sebelumnya**, juga bila situsnya berhenti menjawab. Lima deploy terakhir bisa dibatalkan dari riwayatnya. Database disalin sebelum migrasi baru dan hanya dikembalikan bila Anda memintanya.
- **Operator**: akun yang hanya mengurus situs dan database yang Anda pilih.
- **Peringatan lewat Telegram**, bersama ntfy atau menggantikannya.

### Berubah
- Pembaruan ini menambahkan dua baris ke pengaturan nginx untuk statistik dan WAF, setelah cadangannya dibuat dan perubahannya diuji. Bila nginx menolaknya, semuanya tetap seperti semula.
- Cron dan worker yang sudah ada mulai dicatat pada kali berikutnya dijalankan.

## 0.4.0 (27 Desember 2026)

Ini pembaruan terakhir yang membutuhkan Terminal: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

### Baru
- **MacPanel memperbarui dirinya sendiri.** Lonceng memberi tahu bila ada versi baru, dan **Perbarui MacPanel** di halaman Pembaruan memasangnya, dengan kemajuannya di layar. Versi baru dibangun dulu di folder terpisah. Versi lama dan database panel disimpan, lalu dikembalikan sendiri bila versi baru tidak menyala. Situs dan database tetap berjalan. Tidak ada yang dipasang sebelum Anda menekan tombolnya. Di Terminal: `lab update apply panel`.

## 0.3.1 (25 Desember 2026)

Untuk memperbarui dari 0.2.0 atau 0.3.0: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

Situs, database, dan akun tetap seperti semula, dan tidak ada yang perlu disiapkan ulang.

### Berubah
- Ringkasan tidak lagi mengulang daftar peringatan. Judulnya hanya menghitung masalah penting, dengan tombol **Lihat** yang membuka lonceng. Peringatan yang lebih kecil hanya ada di lonceng.
- **Tandai dibaca** menyingkirkan peringatan dari lonceng dan dari Ringkasan, tidak hanya menghilangkan angkanya. Peringatan itu menunggu di **Sudah dibaca** dan tampil sebagai baru lagi bila memburuk atau terulang. Membuka halaman sebuah peringatan tidak lagi menandainya dibaca.
- Disk backup yang dicabut dilaporkan mulai satu hari sebelum backup berikutnya, bukan saat Anda mencabutnya, dan sekali lagi bila backupnya terlambat. Mencabutnya tidak lagi memunculkan dua peringatan.

### Diperbaiki
- Menghapus cache paket (`lab proxy purge`) tepat saat sebuah unduhan selesai tidak lagi membuat paket itu macet. Dulu `npm install` ikut menggantung karenanya.

## 0.3.0 (25 Desember 2026)

Untuk memperbarui dari 0.2.0: `cd ~/MacPanel/server/panel && git pull --ff-only && ./install.sh --yes`

Situs, database, dan akun tetap seperti semula, dan tidak ada yang perlu disiapkan ulang.

### Baru
- **Ubah** dan **Jeda** untuk worker dan cron. Formulirnya terbuka dengan isi tugas saat ini. Hanya yang Anda ubah yang diganti, dan versi lama kembali bila yang baru tidak bisa dimuat. Tugas yang dijeda tetap mati setelah Mac dimulai ulang.
- Peringatan, juga di ponsel Anda, bila sebuah cron gagal atau sebuah worker terus berhenti.
- **Pulihkan dari backup** bisa mengembalikan satu situs atau database di Mac yang sama. Centang untuk menggantinya: versi yang sekarang disimpan dulu dan dikembalikan bila gagal, dan **Versi yang disimpan** menukar keduanya kapan pun Anda mau. Berkas `.env` dan pengaturan situs tidak berubah.

### Diperbaiki
- Dua dump dari database yang sama dalam satu detik tidak lagi saling menimpa.
- Pindah ke WARP saat **Semua aplikasi** menyala tidak lagi memutus browser hingga satu menit lamanya, dan tidak lagi meninggalkan peringatan bahwa proxy sistem dimatikan.

## 0.2.0 (25 Desember 2026)

Untuk memperbarui dari 0.1.0: `cd ~/MacPanel/server/panel && git fetch && git switch stable && ./install.sh --yes`

Versi yang sudah dirilis ada di branch `stable`. Situs, database, dan akun tetap seperti semula. Berkas nginx yang Anda ubah sendiri dipertahankan: versi barunya disimpan di sebelahnya sebagai `.new`, dan installer menyebutkannya di akhir.

### Baru
- **Sistem > Proxy** mengirim lalu lintas Mac lewat Cloudflare WARP, Tor, proxy Anda sendiri, atau akun Trojan, VLESS, VMess, Shadowsocks, atau Hysteria2. Yang ikut adalah aplikasi yang mengikuti pengaturan proxy macOS, atau semua aplikasi. Bila koneksinya putus, penjaga mematikan proxy sampai koneksi itu kembali; dalam mode ketat, lalu lintasnya ditahan.
- **Sistem > DNS** punya DNS terenkripsi untuk Mac ini dan perangkat Tailscale Anda, serta uji yang menunjukkan apakah jaringan Anda mencegat DNS.
- **Pulihkan dari backup** di halaman Backup: pilih backup, centang situs, database, worker, dan cron, baca rencananya, lalu lihat hasil untuk masing-masing. Ini juga cara pindah ke Mac baru, tetapi hal itu belum pernah dicoba di mesin kedua.
- Backup bisa disimpan di disk eksternal, dan sebuah backup hanya dihitung bila checksum-nya sudah diverifikasi di sana. Berkas `.env` dan rahasia lain hanya ikut bila Anda memberi kunci publik `age`, dan saat itu isinya dienkripsi.
- **Rahasia di backup**, kartu baru di halaman Backup, menerima kunci publik `age` Anda, memasang `age` bila belum ada, dan langsung menawarkan backup. Sebelumnya ini hanya bisa dari Terminal. Kunci privat yang salah tempel ditolak di browser dan tidak pernah dikirim.
- Tab **Log** sebuah situs juga menampilkan log aplikasinya sendiri (Laravel, WordPress) dan error PHP-nya, untuk admin. Semua tampilan log di panel sekarang punya filter, pilihan 100 atau 500 baris, ikuti, salin, dan unduh.
- **Ganti versi** di halaman Database memindahkan MariaDB, MySQL, atau PostgreSQL ke versi mayor yang lebih baru. Pergantiannya dilatih dulu pada sebuah salinan, dan pergantian yang sungguhan dikembalikan sendiri bila ada yang tidak cocok.
- Halaman Docker punya katalog aplikasi seperti Uptime Kuma, Gitea, n8n, dan Vaultwarden, dan menerima katalog tambahan dari repo Git. Data Docker bisa dipindah ke disk eksternal.
- **Tambah situs** dimulai dari tempat kode Anda berada: folder baru, folder yang sudah ada (jenis, folder yang dilayani, dan versi PHP-nya dikenali), repositori Git, atau aplikasi di sebuah port. Repositori privat memakai kunci deploy milik panel, bukan kunci SSH Anda sendiri.
- Tab **Deploy** menyiapkan proyek Laravel yang baru Anda klon: `.env`, database, `composer install`, `APP_KEY`, migrasi, dan tautan storage. Langkah deploy yang baru membersihkan cache Laravel, menautkan storage, dan memulai ulang worker antrean.
- Tab **Publik** sebuah situs membukanya ke internet untuk waktu terbatas lewat Cloudflare Quick Tunnel.
- **Sistem > Firewall & port** memblokir port dari panel. Sebelumnya hanya perintahnya yang ditampilkan.
- Halaman **Keamanan** menampilkan sesi aktif dan riwayat login, dan bisa membatasi perangkat Tailscale mana yang boleh membuka panel. Panel memberi peringatan satu menit sebelum mengeluarkan Anda, dan admin bisa mengatur lamanya dari 15 menit sampai 12 jam.
- Menyalakan 2FA menampilkan kode QR untuk dipindai, di browser dan di Terminal. Kuncinya tetap tersedia sebagai teks, untuk aplikasi autentikator di ponsel yang sedang Anda pakai.
- **Pembaruan otomatis**, bawaannya mati, memasang alat baris perintah yang aman diperbarui seminggu sekali atau sehari sekali, atau hanya memberi tahu Anda. Seri baru PHP, Node, Python, dan Go ditampilkan terpisah dan dipasang berdampingan dengan yang lama.
- Versi yang terpasang tertulis di bagian bawah menu samping dan di **Pengaturan > Tentang MacPanel**, dan `lab --version` menampilkannya. **Pembaruan** membandingkannya dengan versi terbaru.
- Pembersihan disk juga menemukan file besar, installer lama, aplikasi, dan dependensi proyek yang sudah tidak Anda kerjakan. Installer dan aplikasi dipindah ke Tempat Sampah, dan Anda bisa melindungi isi daftarnya.
- Di Mac Intel atau dengan Node versi lama, installer berhenti sebelum mengubah apa pun. Installer juga menyebut apa yang tidak Anda dapatkan bila menjawab `N`, menjelaskan mengapa sebuah kata sandi ditolak lalu bertanya lagi, dan hanya menampilkan yang masih perlu dikerjakan.
- Aksi yang butuh waktu lama berjalan di latar belakang; kemajuan dan hasilnya ada di **Pekerjaan** di bilah atas. Peringatan bisa ditandai dibaca, dan riwayatnya disimpan 30 hari.
- Semua situs lokal memakai satu akhiran, bawaannya `.lab`, yang bisa diganti di **Pengaturan > Domain lokal**.
- `./install.sh --with recommended` juga memasang PHP, database, Redis, dan runtime. Setiap kali dijalankan, tiap bagian diperiksa di akhir, dan pemeriksaan itu bisa Anda ulangi dengan `lab setup check --lang en`.
- MariaDB, MySQL, PostgreSQL, Redis, dan mise bisa dipasang dari panel. Sebelum ada yang diunduh, Anda melihat ukurannya, ruang disk, dan portnya, serta program mana yang menghalangi bila port itu sudah dipakai. Pemasangan yang gagal menyebut sudah sampai mana, dan mencoba lagi melanjutkan dari sana.
- **Mulai di sini** di Ringkasan menampilkan yang masih perlu dikerjakan di Mac baru, dengan tombol untuk tiap langkah, sampai semuanya selesai atau Anda menutupnya. **Pengaturan > Kesehatan pemasangan** menampilkan setiap bagian beserta sebab dan langkah berikutnya, dan panduan memuat langkah singkat untuk situs Laravel pertama Anda.

### Berubah
- Dokumen arsitektur dan catatan keputusan ditulis dalam bahasa Inggris, seperti kodenya.
- Layanan inti yang Anda hentikan sendiri tampil sebagai **Dimatikan** dan tidak lagi memunculkan peringatan, termasuk di ponsel Anda. Layanan yang mati sendiri tetap diperingatkan.
- Akun hanya-baca dan token API di bawah `full` tidak bisa lagi membaca log worker, cron, dan container: seperti log aplikasi, isinya bisa memuat data pengunjung.
- Ada tujuh gaya, sebelumnya empat, dan Studio menjadi bawaan yang baru. Gaya yang sudah Anda pilih tidak berubah.
- Panduan, pesan dari server, log pekerjaan, dan peringatan di ponsel tersedia dalam bahasa Inggris selain bahasa Indonesia.
- Memori, proses, paket, DNS, dan Tailscale punya tab sendiri di halaman Sistem. Uninstall dipindah ke bagian bawah Pengaturan.
- **Hentikan** membuat layanan tetap mati setelah Mac dimulai ulang, sampai Anda menekan **Mulai**. Sebelumnya MariaDB, 9Router, dan Uptime Kuma menyala lagi sendiri. Bila Anda menghentikan salah satunya dengan 0.1.0, jalankan `lab service stop mariadb` (atau `9router`, `uptime-kuma`) satu kali setelah pembaruan.
- Database yang mati tidak lagi membatalkan backup. Sisanya disimpan, backup itu ditandai **Sebagian**, dan backup terakhir yang masih memuat database itu dipertahankan.
- Halaman Backup diawali dengan backup terakhir: kapan dibuat, di disk mana, apakah bisa dibaca sekarang, dan apa yang kurang di dalamnya.
- Push yang datang saat deploy sedang berjalan di-deploy sesudahnya, bukan diabaikan.
- Uninstall mencakup semua yang dipasang panel dan menampilkan daftar lengkapnya dulu. Database yang tidak ada di backup dibiarkan.
- PHP 8.6 ke atas bisa dipakai. Versi PHP atau runtime yang masih dipakai situs, worker, atau cron tidak bisa lagi dihapus.
- Menghapus situs bisa sekaligus menghapus foldernya. Folder itu disimpan di `backup/replaced` sampai Anda menghapusnya permanen.
- Worker dan cron PHP yang baru memakai versi PHP dari situs yang memiliki foldernya. Yang sudah ada tidak berubah.
- Tombol Docker **Bersihkan tak terpakai** sekarang bernama **Bersihkan sisa build**. Fungsinya sama.
- Backup tanpa database sebuah aplikasi Docker ditandai **Sebagian** bila datanya mungkin lebih baru daripada backup terakhir yang memuatnya, dan backup terakhir itu dipertahankan. Sebelumnya hanya log yang menyebutkannya.

### Diperbaiki
- Jam ditulis dalam format 24 jam dengan titik dua di semua tempat, seperti pada jadwal. Sebelumnya satu kartu bisa menampilkan `2:31 AM` (atau `02.31`) di sebelah `02:30`.
- Pencarian: tebakan salah ketik hanya tampil bila tidak ada hasil lain yang cocok, jadi `api` tidak lagi menemukan Mailpit.
- Runtime: contoh versi di kolomnya adalah versi yang memang diterima.
- Saat pembaruan otomatis dimatikan, pilihan itu disimpan dulu, baru tugas latar belakangnya dihapus. Jadi bila terputus di tengah jalan, pembaruan otomatis tidak lagi tertulis "menyala" padahal tidak ada yang berjalan.
- Pengaturan: lingkaran untuk warna sendiri menampilkan pipet, bukan titik hijau yang tampak seperti warna yang sudah dipilih.
- Saat disk penuh, pekerjaan latar belakang (misalnya Pembersihan) bisa diikuti sampai selesai. Sebelumnya pekerjaan itu berjalan, tetapi panel menampilkan galat tanpa hasil.
- Dialog konfirmasi memberi tahu akun hanya-baca bahwa aksinya akan ditolak, bukan memintanya mengetik nama lebih dulu.
- Layanan yang portnya dipakai program lain tidak lagi tampil sebagai berjalan, dan saat dinyalakan, panel menyebut program mana yang menghalangi.
- Memulihkan dump PostgreSQL dulu mengosongkan baris tabel yang diawali `GRANT`, `REVOKE`, atau `ALTER ... OWNER`, dan baris MySQL dan MariaDB kehilangan teks seperti `DEFINER=...`. Bila Anda pernah memulihkan dump dengan 0.1.0 dan isinya mungkin memuat baris seperti itu, pulihkan lagi.
- Backup yang berhenti di tengah jalan dulu dihitung sebagai yang terbaru, dan backup gagal di Mac yang belum memasang ketiga mesin database.
- Memperbarui PHP dulu bisa membuat semua situs PHP menjawab 502.
- Bila pembaruan MacPanel gagal dibangun, panel yang sedang berjalan kehilangan tampilannya. Sekarang tampilan lama dipertahankan sampai yang baru siap.
- Ringkasan dulu menyebut semua layanan berjalan padahal ada situs yang mati atau disk hampir penuh. Worker yang sudah berhenti tampil sebagai terjadwal, dan cron yang gagal hanya menampilkan sebuah angka.
- Isian domain tambahan dan batas IP sebuah situs dulu hanya menerima satu baris saat diketik, situs yang dijeda tidak bisa dihapus dari panel, dan formulir worker dan cron tidak memuat PHP 8.2.
- Panel dulu kehilangan jejak aksi yang berjalan lebih dari 5 menit, dan dump di atas 100 MB tidak bisa diunggah. Batasnya sekarang 256 MB.
- Untuk situs yang melayani folder `dist` atau `build`, tab **Deploy** dan **.env** dulu mencari di folder itu, bukan di proyeknya.
- Menghentikan `lab site add` di tengah jalan dulu bisa meninggalkan berkas server web untuk situs yang tidak ada.
- Bila backup yang sama ada di dua disk, hapus dan pindah berlaku untuk salinan yang Anda pilih. Sebelumnya panel mengunci satu dari dua barisnya, dan di Terminal salinan yang salah bisa hilang.
- **Bersihkan** di halaman Backup menghapus persis yang tampil di pratinjau, atau tidak menghapus apa pun bila daftarnya sudah berubah sejak pratinjau itu.

### Keamanan
- dnsmasq, yang menjawab nama `.lab`, dijalankan sebagai root dari berkas yang bisa diubah program apa pun di akun Anda. **Sistem > DNS** atau `lab dns lock` sekarang memindahkan program dan konfigurasinya ke folder yang hanya bisa diubah root, menguji jawabannya, dan mengembalikan semuanya bila dnsmasq berhenti menjawab. `lab dns unlock` kembali ke cara lama.
- Memperbarui Mailpit dari panel dulu membuatnya terbuka ke jaringan rumah. Panel sekarang membandingkan alamat dengarnya sebelum dan sesudah pembaruan, lalu memulihkan atau menghentikan layanan yang menjadi terbuka.
- Percobaan login salah yang dikirim pada saat yang sama sekarang dihitung semuanya, dan tebakan dari tempat lain tidak lagi mengunci perangkat tepercaya Anda.
- Token API dan recovery code 2FA hanya ditampilkan sekali, dan dulu satu klik di luar dialog menutupnya untuk selamanya. Sekarang klik pertama memberi peringatan dulu.
- Log worker, cron, layanan, dan container juga menyamarkan kata sandi dan token di dalam JSON, array PHP, dan alamat database. Sebelumnya bentuk-bentuk itu ditampilkan apa adanya.
- `SECURITY.md` menyebut apa yang sudah ditinjau, apa yang belum, dan alamat yang dihubungi panel dengan sendirinya.

## 0.1.0 (rilis publik pertama, khusus macOS)

MacPanel adalah panel kontrol web yang Anda jalankan sendiri di Mac (Apple Silicon) yang dipakai sebagai server pengembangan: pengalaman seperti aaPanel/cPanel, native, dan hanya bisa dijangkau lewat jaringan privat seperti Tailscale.

**Situs dan runtime:** situs nginx (PHP, statis, reverse proxy), PHP 8.2-8.5 per situs dengan ekstensi PECL, HTTPS lokal (mkcert), aturan rewrite, riwayat konfigurasi dengan pengembalian otomatis, Apache opsional (`.htaccess`) di belakang nginx, proyek Go/Python/Next.js, Composer, deploy, dan webhook GitHub.

**Data:** MariaDB, MySQL, dan PostgreSQL (buat, dump, pulihkan, user tambahan dengan hak akses, ganti kata sandi root), Redis dengan kata sandi wajib, Adminer.

**Operasional:** layanan dan aplikasi opsional, worker dan cron di launchd (tugas jenis Shell, PHP, Node, Python, dan URL, jadwal cron lengkap, `@reboot`), backup lokal terjadwal, pembersihan disk dan memori (`lab clean`, `lab mem`), uninstall bertahap (`lab uninstall`), status Tailscale, pemeriksa layanan yang terbuka ke jaringan, bantuan firewall `pf` (menampilkan perintah `sudo` untuk Anda), Docker opsional lewat Colima.

**Pemantauan:** CPU, memori, disk, bandwidth, dan kesehatan perangkat keras beserta riwayatnya, serta peringatan (di panel dan push ntfy opsional).

**Keamanan:** hanya mendengarkan loopback, kata sandi + TOTP (per akun), verifikasi ulang untuk aksi berbahaya, log audit berantai hash, peran admin/hanya-baca, token API bertingkat dengan `panelctl`, CSP ketat, tanpa shell web, tanpa `sudo` dari web.

**Antarmuka:** empat gaya (Kertas Teknis, Bengkel, Ruang Mesin, Kaca Dingin) dengan terang/gelap dan warna aksen, pencarian global (Ctrl K), menu profil dengan avatar atau foto, bahasa per akun (Indonesia dan Inggris, bahasa lain bisa ditambah dengan satu berkas), kerangka halaman selama memuat, menyesuaikan layar sampai 320 px, aksesibel (keyboard, target sentuh 44 px, gerakan dikurangi), logo panel dan favicon yang bisa diatur.

**Pemasangan:** `./install.sh` (tidak pernah memakai `sudo`; `--dry-run` menampilkan rencananya), dengan panduan di akhir untuk membuat akun admin.

### Batasan
- Hanya macOS di Apple Silicon dengan Homebrew. Linux belum didukung.
- Antarmukanya lengkap dalam bahasa Indonesia dan Inggris, tetapi panduan di dalam panel, teks peringatan perangkat keras, jaringan, dan perkiraan disk, keterangan katalog pembersihan disk, serta pesan galat server hanya berbahasa Indonesia.
- Backup hanya lokal (tidak diunggah ke tempat lain). Tidak ada ACME/Let's Encrypt (hanya mkcert lokal), tidak ada notifikasi email/Telegram/webhook (push ntfy ada).
- Langkah sistem dari installer diperiksa di mesin pembuatnya, bukan di Mac yang baru disiapkan.
