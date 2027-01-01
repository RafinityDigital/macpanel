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
