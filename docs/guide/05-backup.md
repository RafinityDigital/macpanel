# Backup

## Isi backup
Setiap backup berisi: berkas semua situs (`wwwroot`), dump seluruh database (MariaDB, MySQL, PostgreSQL), berkas konfigurasi pribadi (dotfiles), kunci publik SSH, dan snapshot database panel, ditambah daftar kontrol `SHA256SUMS` untuk memeriksa keutuhan. Bila Docker sedang berjalan, dump database dari container PostgreSQL aplikasi Docker (nama berakhiran `-postgres-N`) ikut disimpan; bila Docker mati, bagian itu dilewati dan dicatat di log. Ikut juga `manifest.json` (daftar paket Homebrew, runtime, ekstensi PHP, layanan, situs, worker) dan `config.tar.gz` (php.ini, pool PHP, my.cnf, dnsmasq, LaunchAgent). Berkas konfigurasi yang tampak memuat rahasia tidak ikut dan namanya disebut di manifest. Mesin database yang belum dipasang dilewati. Kunci privat SSH, kunci enkripsi TOTP, dan CA sertifikat sengaja tidak ikut. Volume Docker juga tidak ikut. Cara memulihkan ada di bab Pasang ulang. Arsip disimpan di folder `backup/`.

## Rahasia terenkripsi (opsional, sangat disarankan)
Berkas `.env` situs, data 9Router, `db.env`, `redis.env`, kredensial database per proyek, dan koneksi proxy **tidak** ikut dalam teks biasa. Bila Anda memberi **kunci publik** `age`, semuanya dibungkus dalam satu berkas `secrets.tar.gz.age` yang hanya bisa dibuka pemegang kunci privatnya:

1. Di perangkat yang Anda percaya (bukan Mac): `age-keygen -o kunci-age.txt`. Simpan berkas itu di tempat aman di luar Mac ini. Jangan kirim isinya ke siapa pun, termasuk ke chat.
2. Ambil baris `Public key: age1...` (kunci publik aman dibagikan), lalu: `lab backup dest set --age-recipient age1...`.
3. Memulihkan: `age -d -i kunci-age.txt secrets.tar.gz.age | tar -xzf - -C ~`.
4. Opsional: simpan juga salinan kunci privat di Keychain Mac agar pemulihan cepat, lalu baca lewat `security find-generic-password -s nama-layanan -w | age -d -i - secrets.tar.gz.age | tar -xzf - -C ~`. Salinan di Keychain tidak menggantikan salinan offline: bila Mac rusak, Keychain ikut hilang.

Tanpa kunci publik, langkah ini dilewati dengan pesan jelas di log; tidak ada rahasia yang disimpan dalam teks biasa.

## Lokasi backup (satu lokasi, bisa dipilih)
Backup ditulis ke **satu lokasi** dalam satu waktu. Di kartu **Lokasi backup** (halaman Backup) Anda memilih antara disk internal dan disk eksternal apa pun yang sedang terpasang. Daftar diambil dari sistem (bukan daftar tetap), lengkap dengan format dan sisa ruangnya, jadi disk baru muncul sendiri.

- **Disk internal bukan backup sungguhan**: bila Mac rusak atau hilang, backup ikut hilang. Panel memberi peringatan saat Anda memilihnya. Pilih disk eksternal bila ada.
- **Format exFAT, FAT, dan NTFS tidak punya izin berkas.** Backup berisi dump database, jadi siapa pun yang mencolok disk itu ke komputer lain bisa membacanya. Panel memperingatkan format ini. APFS (sebaiknya terenkripsi) lebih aman.
- Disk eksternal menyimpan backup di folder `macmini-backup/<tanggal-jam>/`. Panel menyusun backup di disk internal, menyalinnya ke disk, **memverifikasi checksum**, baru menganggapnya selesai.
- **Nama disk bukan penanda.** Folder `macmini-backup` dibuat saat Anda memilih disk itu, dan backup hanya ditulis bila folder itu ada. Disk lain yang kebetulan bernama sama tidak akan ditulisi. Bila disknya baru diformat ulang, pilih lokasinya lagi (disk internal dulu, lalu disk itu).
- **Disk dicabut**: barisnya tetap ada di daftar dengan label *Tidak ditemukan*, dan tombol Jelajahi/pilih dinonaktifkan. Ringkasan menampilkan peringatan lokasi tidak ditemukan. Saat jadwal tiba dan disk tidak ada, backup **dilewati dengan peringatan** (bukan gagal diam-diam) dan berjalan sendiri begitu disk dicolok, hanya bila memang sudah waktunya. `lab backup run` manual gagal dengan pesan jelas.
- **Mengganti lokasi** tidak memindahkan backup lama: backup lama tetap di tempatnya dan tetap tampil di daftar dengan lokasinya. Pilih backup lalu **Pindahkan ke lokasi yang dipakai** untuk membawanya: tiap backup disalin, checksum diverifikasi, baru aslinya dihapus (gagal verifikasi = aslinya tetap).
- Retensi (jumlah dan umur) hanya berlaku di lokasi yang dipakai. Backup di lokasi lama tidak dipangkas otomatis; hapus manual bila perlu.
- Memilih lokasi **mematikan salinan offsite lama** (di bawah): modelnya kini satu lokasi.
- Dari terminal: `lab backup loc list` (JSON), `lab backup loc set --loc internal` atau `--loc "/Volumes/<disk>"`, `lab backup loc move --names <tanggal-jam> ...`. Disk lama yang tidak dipakai lagi: tombol **Hapus dari daftar** (atau `lab backup loc forget --loc "/Volumes/<disk>"`) menghapusnya dari daftar tanpa menyentuh isi disk; hanya untuk disk yang tidak terpasang dan bukan lokasi aktif.

## Salinan offsite lama (disk eksternal)
Bagian ini berlaku bila Anda belum memilih lokasi di kartu **Lokasi backup**. Memilih lokasi mematikan salinan offsite ini. Salinan di disk yang sama bukan backup sungguhan. Atur tujuan di disk eksternal:

- `lab backup dest set --dir "/Volumes/<nama disk>/<folder>"` (folder harus sudah ada dan bisa ditulis).
- Setiap backup lalu disalin ke `macmini-backup/<tanggal-jam>/` di disk itu, **diverifikasi dengan checksum**, dan jumlahnya mengikuti retensi lokal. `lab backup dest status` menampilkan hasil terakhir.
- Panel baru menyatakan offsite aman bila salinan terakhir lolos verifikasi, berumur kurang dari 14 hari, dan masih ada di disk. Bila disk belum dicolok atau penyalinan gagal, muncul **peringatan** di panel, bukan diam-diam.

## Jadwal dan retensi
- Backup otomatis dijalankan oleh launchd. Di halaman **Backup** Anda bisa mengatur jam, **interval (1 sampai 30 hari)**, retensi, dan **mematikan backup otomatis** sama sekali bila disk terasa penuh. Saat dimatikan tidak ada salinan baru sampai dinyalakan lagi atau "Jalankan sekarang" ditekan; backup manual tetap berjalan. Backup yang terlewat karena Mac mati dikejar sekali, sekitar lima menit setelah login. Semua database yang terpasang wajib ikut: bila salah satu mesinnya mati, seluruh backup itu dibatalkan dan pesannya menyebut mesin yang mana.
- Dari terminal: `lab backup config set --time 02:30 --keep 7 --every-days 2` (interval) dan `--enabled no` (matikan). `lab backup run` selalu menjalankan backup walau jadwal mati.
- Retensi menurut jumlah arsip (`KEEP`) dan umur (`DAYS`). Arsip terbaru tidak pernah dihapus.
- Peringatan "backup terakhir sudah lama" mengikuti jadwal: harian 36 jam, tiap N hari = N hari ditambah 12 jam.

## Halaman Backup
- Lihat daftar arsip dan ukurannya.
- **Jelajahi** isi arsip dan ekstrak berkas atau folder ke `backup/restore/`; berkas aslinya tidak ditimpa. Bagian atas jendela menyebut **di disk mana** arsip berada, **jalur lengkapnya** (dengan tombol salin), ukuran, dan jumlah berkas. Tiap baris menampilkan ukuran dan tanggal ubah (ukuran folder = jumlah semua isinya), remah jalur di atas daftar bisa diklik untuk naik tingkat, dan daftar panjang dibagi per halaman dengan kotak cari. Pembacaan pertama sebuah arsip besar butuh beberapa detik (isinya diindeks); sesudahnya setiap folder terbuka seketika.
  - Hasil ekstrak ada di **Mac**, bukan di komputer yang Anda pakai untuk membuka panel. Jalurnya ditampilkan setelah selesai.
  - Nama berisi tanda kurung, kurung siku, atau `%` (mis. folder `(main)` atau `[id]`) bisa dibuka dan diekstrak. Nama yang memuat titik koma, tanda dolar, backtick, pipa, kurung sudut, garis miring terbalik, tanda kutip ganda, bintang, atau tanda tanya ditampilkan tetapi tidak bisa diekstrak, dan baris itu diberi penjelasan.
  - Berkas `._nama` (metadata macOS) disembunyikan dari daftar; tetap ikut saat folder induknya diekstrak.
- **Bersihkan**: hapus per pilihan atau otomatis menurut retensi, dengan pratinjau sebelum dijalankan. Hanya berkas berpola dump atau ekstrak yang dihapus.
- **Pulihkan dari backup**: untuk pindah ke Mac baru. Situs, database, worker, dan cron yang Anda centang dikembalikan sekaligus; yang sudah ada tidak ditimpa. Disk yang belum terhubung disebut namanya. **Periksa backup** hanya membaca, jadi aman dipakai untuk menguji backup Anda. Langkahnya ada di bab Pasang ulang.

## Penting
Bila lokasi backup adalah disk internal, backup disimpan di disk yang sama dengan data. Itu melindungi dari salah hapus, tetapi **bukan** dari kerusakan disk atau kehilangan perangkat. Pilih disk eksternal di kartu **Lokasi backup**, dan uji pemulihan secara berkala (**Pulihkan dari backup**, tombol **Periksa backup**).
