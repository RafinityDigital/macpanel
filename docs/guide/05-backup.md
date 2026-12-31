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
