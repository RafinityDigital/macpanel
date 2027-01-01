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
