# Desain dan model ancaman

Versi bahasa Inggris: [DESIGN.en.md](DESIGN.en.md). Ubah keduanya bersamaan.

Dokumen ini menjelaskan apa yang dilindungi MacPanel, dari siapa, dan dengan cara apa. Struktur kodenya ada di [architecture/README.md](architecture/README.md), aturan untuk pelapor celah di [SECURITY.md](../SECURITY.md).

## 1. Tujuan dan batas

**Tujuan:** antarmuka web di atas perintah `macpanel`, supaya Mac yang dipakai sebagai server pengembangan bisa dikelola seperti dengan aaPanel atau cPanel.

**Sengaja tidak ada:** pengelola berkas, terminal web, FTP, server email, dan akses panel dari internet publik.

## 2. Bagian-bagiannya

```
browser -> nginx panel.<tld> (TLS mkcert, hanya tailnet) -> panel (Go, 127.0.0.1:9100)
                                                              |- SQLite: akun, sesi, audit, job, metrik
                                                              '- macpanel (Python): brew, nginx, launchd, mise, database, docker
```

- Panel adalah satu biner Go, dijalankan LaunchAgent `com.macminiops.panel` sebagai pengguna biasa. UI React disajikan sebagai berkas statis.
- Database panel ada di `~/.config/macminiops/panel/panel.db`. Kunci untuk mengenkripsi rahasia TOTP ada di Keychain macOS.
- Penerima webhook deploy adalah listener terpisah di loopback (port 9101).
- WAF dan statistik per situs adalah pengaturan nginx di `~/MacPanel/server/nginx/guard/` yang dimuat untuk setiap situs. Panel membaca log nginx; pengunjung situs tidak pernah melewati panel.
- Akhiran domain bawaan `.lab`, dapat diganti lewat `macpanel domain`.

## 3. Model ancaman

Yang dilindungi: akun macOS pemiliknya, yaitu kode, kunci SSH, database, dan backup. Panel yang bisa menjalankan perintah berarti **bila panel dibobol, akun itu ikut dikuasai.** Risiko ini tidak bisa dihilangkan, hanya dipersempit.

| Ancaman | Penanganan |
|---|---|
| Orang di jaringan rumah menjangkau panel | Panel hanya di `127.0.0.1`; nginx hanya menerima tailnet; daftar perangkat yang boleh membuka panel dapat dipersempit di halaman Keamanan |
| Menebak kata sandi | argon2id, penguncian di server, TOTP (bisa dimatikan per akun), peringatan login gagal dan login dari perangkat baru |
| Melewati login | Tiap rute punya tingkat akses di satu tabel; tes memastikan rute selain yang publik menolak permintaan tanpa sesi |
| Pencurian sesi dan CSRF | Cookie `__Host-` dengan `HttpOnly`, `Secure`, `SameSite=Strict`; token CSRF per sesi; pemeriksaan `Origin`; CSP `default-src 'self'` |
| Injeksi perintah | Perintah `macpanel` tetap dengan argumen berupa list, tanpa shell; setiap parameter divalidasi; lingkungan proses dibersihkan |
| Sesi yang ditinggal terbuka | Aksi berbahaya meminta kata sandi ulang (berlaku 15 menit); penghapusan juga meminta nama target diketik ulang |
| Repositori yang diklon menjangkau di luar foldernya, atau kunci SSH pemilik dipakai tanpa ditanya | Hanya alamat `https://` dan `git@host:`; repositori privat memakai kunci milik panel; sidik jari server diterima sekali; hook dan submodule dimatikan; situs yang berkasnya menunjuk ke luar proyek ditolak |
| Salinan uji mengirim email atau menagih pelanggan sungguhan, atau dibuat oleh orang luar | Salinan berjalan tertutup dari internet dan kunci layanan luarnya dikosongkan; push hanya memperbarui salinan yang sudah ada, dan pull request atau fork diabaikan; pengaturan dan config salinan tidak bisa diubah dari panel, supaya tidak keluar dari kotaknya; sambungan keluar dan alamat publik hanya untuk admin |
| Rahasia bocor lewat log | Kata sandi hanya lewat stdin atau berkas 0600; keluaran perintah disaring sebelum disimpan |
| Menghapus jejak | Jejak audit berantai hash; `panel audit verify` memeriksanya |
| Token API bocor | Hanya hash yang disimpan, ada masa berlaku dan tiga tingkat; login, kredensial, `.env`, dan pengelolaan akun tidak pernah terbuka untuk token |

**Risiko yang tersisa:**
- Siapa pun yang sudah menguasai akun macOS pemilik panel bisa mengubah database dan jejak auditnya. Rantai hash mendeteksi perubahan, tidak mencegahnya.
- Admin dengan sesi penuh bisa membuat tugas bertipe Shell. Isinya skrip bebas yang berjalan sebagai akun itu. Ini fitur, dan dijaga dengan kata sandi ulang serta pencatatan.
- Memasang paket, menjalankan deploy, dan memulihkan situs menjalankan kode proyek atau kode pihak lain sebagai akun itu.
- Beberapa bagian belum diperiksa dari sisi keamanan. Daftarnya ada di [SECURITY.md](../SECURITY.md).

## 4. Autentikasi

- Tidak ada halaman pendaftaran di web. Akun pertama dibuat di Terminal dengan `panel user add`; admin bisa menambah akun lain dari panel dengan kata sandi sementara yang wajib diganti.
- Kata sandi: argon2id (64 MB, 3 putaran, 2 jalur), minimal 12 karakter.
- TOTP RFC 6238, toleransi satu langkah. Langkah yang sudah dipakai ditolak. Sepuluh recovery code disimpan sebagai hash dan sekali pakai. Kuncinya tampil sekali, sebagai kode QR dan teks. Kode QR dibuat di Mac ini (`internal/qr`), jadi kuncinya tidak melewati layanan luar.
- Sesi: token acak 256 bit yang disimpan sebagai hash; berakhir setelah 30 menit tidak disentuh (admin dapat memilih 15 menit sampai 12 jam) atau 12 jam sejak masuk.
- Penguncian dalam jendela 15 menit: 5 percobaan salah per akun dari satu alamat IP, 20 per akun dari semua alamat, dan 10 per alamat IP. Jatahnya diambil sebelum kata sandi diperiksa, jadi permintaan serentak ikut terhitung. Perangkat tepercaya, kode 2FA (5 per akun), dan sesi yang sudah masuk punya hitungan sendiri, supaya tebakan orang lain tidak mengunci pemiliknya. Mengganti kata sandi membuka kuncinya.
- Perangkat tepercaya melewati TOTP selama 30 hari, maksimal 10 per akun. Kata sandi ulang untuk aksi berbahaya tetap diminta.
- Peran `viewer` hanya bisa membaca dan mengelola akunnya sendiri.
- Peran buatan admin (tabel `roles`, `internal/store/roles.go`) terdiri dari hak. Akunnya hanya menjangkau situs dan database yang dipilih admin. Rute yang terbuka untuk tiap hak ada di satu daftar (`internal/core/operator.go`); rute di luar daftar ditolak, jadi rute baru selalu mulai tertutup, dan hak baru selalu mulai mati. Peran yang hilang, nonaktif, atau tidak terbaca berarti akunnya tidak bisa masuk. Di database akun ini tetap tertulis `operator`, supaya panel versi lama tetap membatasinya. Akun ini tidak punya token API dan hanya melihat pekerjaan yang ia mulai sendiri, ditambah pembaruan salinan uji situsnya lewat webhook. Aksesnya ke salinan uji selalu diturunkan dari situs asalnya. Batas ini berlaku untuk panel, bukan untuk Mac-nya: deploy menjalankan kode proyek sebagai akun pemilik, jadi siapa pun yang bisa mengubah kode itu bisa membaca berkas lain di akun tersebut.

## 5. Menjalankan perintah

Handler menjalankan `macpanel` lewat `internal/core/runner.go`: biner tetap, argumen berupa list, lingkungan dibersihkan, batas waktu dengan penghentian seluruh grup proses, dan keluaran dibatasi 256 KB. Satu-satunya paket domain yang memanggil program langsung adalah pengumpul metrik di `internal/system`, tanpa masukan dari pengguna.

Aksi yang mengubah keadaan tercatat di riwayat pekerjaan dan audit. Aksi panjang berjalan di latar belakang satu per satu; yang terpotong karena panel dimulai ulang ditandai terputus.

## 6. Yang memakai root

Panel dan `macpanel` berjalan sebagai pengguna biasa. Ada dua bentuk penggunaan root.

**Langkah `sudo` sekali pakai.** Beberapa aksi meminta kata sandi login Mac: domain lokal, DNS terenkripsi, mengunci berkas dnsmasq dan mengembalikannya, pasang dan hapus WARP, pasang pengelola firewall, serta menyiapkan dan menghapus cakupan Semua aplikasi. Kata sandi diteruskan lewat stdin ke satu perintah `macpanel` yang tetap, tidak disimpan, dan disamarkan dari keluaran. Semua fitur itu berbagi satu pembatas: 5 kata sandi salah dalam 10 menit.

**Layanan root kecil yang dipasang pemilik.**

| Layanan | Yang diterima dari akun biasa | Batasnya |
|---|---|---|
| Pengelola firewall (`com.macminiops.fw-helper`, `cmd/fwhelper`) | Empat operasi lewat socket Unix: status, atur satu port, konfirmasi, dan copot (membuka semua port yang diblokir) | Hanya akun yang memasangnya; port 22 tidak bisa diblokir; port penting tidak bisa diblokir total; perubahan bisa kembali sendiri |
| Pemuat aturan pf (`com.macminiops.pf-block`) | Tidak ada; membaca daftar port milik root | Hanya memuat aturan blokir, saat boot dan saat daftarnya berubah |
| Semua aplikasi (`com.macminiops.tun`, `/Library/MacPanelTun`) | Satu berkas permintaan pendek: aksi, nomor port, dan alamat IP server VPN | Isi harus cocok pola tetap; `mihomo` dijalankan dari salinan milik root dengan sidik jari SHA-256 yang dipatok; akun dan kata sandi VPN tidak pernah dikirim |
| dnsmasq, sesudah dikunci (`com.macminiops.dnsmasq`, `/Library/MacPanelDNS`) | Tidak ada; `macpanel` mengubah konfigurasinya hanya lewat skrip milik root, sesudah kata sandi Mac | Paling banyak dua akhiran, dua alamat, dan dua server tujuan, masing-masing harus cocok pola tetap; pilihan yang menjalankan program atau menulis berkas tidak bisa dituliskan; programnya salinan milik root yang hanya memuat pustaka macOS; perubahan yang membuat jawabannya berhenti dibatalkan |

Mode Semua aplikasi selalu mulai sebagai percobaan yang berakhir sendiri. Batas waktunya ditegakkan layanan root itu, sehingga jaringan kembali walau panel atau browser mati. Program lain di akun yang sama juga bisa mengirim permintaan ke pengelola firewall dan layanan ini, jadi keduanya bukan pelindung dari malware yang sudah berjalan di akun tersebut.

DNS terenkripsi tidak menambah layanan root milik MacPanel: `dnscrypt-proxy` berjalan sebagai pengguna biasa di belakang dnsmasq. Cloudflare WARP membawa layanan sistemnya sendiri.

**`tailscaled` dari Homebrew, dan `dnsmasq` selama belum dikunci,** juga berjalan sebagai root, lewat `sudo brew services`. Folder Homebrew dan konfigurasi dnsmasq di dalamnya milik akun biasa, jadi program apa pun di akun itu bisa mengubah apa yang dijalankan root pada start berikutnya. Keduanya bukan batas terhadap malware. Sesudah dikunci dnsmasq tetap dimulai sebagai root, karena port 53 di satu alamat membutuhkannya; tepat sesudahnya ia turun menjadi `nobody`.

## 7. Konfigurasi nginx

- Pengaturan lewat formulir menghasilkan konfigurasi dari model. Editor mentah dan hasil formulir melewati pemeriksa kebijakan yang sama (`internal/sites/nginxconf.go`): hanya direktif yang diizinkan, setiap blok server wajib membatasi akses ke tailnet, `root` harus di bawah `wwwroot`, jalur berkas tidak boleh keluar dari sana lewat `..` atau variabel dari pengunjung, dan `proxy_pass` hanya ke `127.0.0.1`.
- Menyimpan: cadangkan versi lama, tulis atomik, `nginx -t`, reload. Gagal di tahap mana pun mengembalikan versi lama.
- Batasnya: pemeriksa kebijakan adalah parser sendiri, jadi pada kasus langka tafsirnya bisa berbeda dari nginx. `nginx -t` hanya memeriksa sintaks.
- Akses publik sementara memakai listener loopback terpisah per situs, selalu berbatas waktu, dan menolak situs sistem.

- WAF bekerja dengan pola pada alamat halaman dan nama browser, daftar alamat IP, dan batas laju. WAF hanya mencatat sampai admin mengubah sebuah situs ke mode blokir; daftar blokir berlaku di mode apa pun. Situs panel sendiri tidak ikut, dan alamat perangkat yang sedang dipakai tidak bisa diblokir, supaya tidak ada yang mengunci dirinya sendiri.
- Isi formulir diperiksa di alamat publik oleh proses terpisah (`panel inspect`), karena proses itu mengurai kiriman orang asing. Panel hanya membaca catatannya lewat `macpanel waf body`: halaman, nama kolom, dan nomor aturan, tidak pernah isinya. Bila proses itu mati, situs tetap terbuka dan pemilik diberi tahu.
- Sedang diserang: di alamat publik, nginx hanya meneruskan browser yang membawa izin bertanda tangan. Izinnya diberikan oleh proses `panel inspect` sesudah browser mengerjakan hitungan kecil, dan terikat pada situs, alamat IP, dan waktu. nginx memeriksanya sendiri dan juga mengakhiri modenya sendiri, jadi panel yang mati tidak membuat situs tertutup. Bila prosesnya mati, situs tetap terbuka dengan batas kecepatan saja.
- Daftar alamat jahat diunduh sebagai data, tidak pernah dijalankan, dan dicocokkan di nginx. Alamat pengunjung tidak dikirim ke sumbernya.
- Temuan di formulir ikut dihitung untuk blokir otomatis. Yang membedakan penyerang dari penulis artikel adalah polanya: alat serang terus mencoba hal lain dengan isian pendek, sedangkan penulis mengulang temuan yang sama di teks panjang. Jadi yang dihitung adalah kiriman dengan macam temuan baru di isian sampai 100 huruf: 10 kiriman seperti itu dalam 90 detik cukup untuk diblokir. Yang juga dikirim pengunjung biasa pada beberapa hari tidak dihitung. Tanda "biasa" itu hanya mengubah hitungan, tidak pernah membuka sesuatu.

## 8. Docker

Compose diperiksa dengan daftar izin sebelum dijalankan: opsi yang tidak dikenal ditolak. Yang ditolak antara lain `privileged`, jaringan host, `cap_add`, `devices`, `provider`, berkas dan mount di luar `wwwroot`, `docker.sock`, dan port yang tidak diikat ke `127.0.0.1`. Aplikasi katalog hanya boleh memakai folder, volume, dan jaringannya sendiri. Hanya `wwwroot` yang dibagikan ke VM Colima. Aplikasi dari sumber katalog tambahan ditandai belum diverifikasi dan perlu persetujuan.

## 9. Backup dan rahasia

Kunci TOTP, rahasia webhook, topik ntfy, dan token bot Telegram disimpan terenkripsi di database panel (AES-GCM, dengan kunci dari Keychain macOS). Isinya tidak pernah ditampilkan lagi sesudah disimpan.

`.env`, kredensial database, dan koneksi proxy hanya masuk backup dalam arsip terenkripsi `age`. Tanpa kunci publik, bagian itu dilewati. Kunci privat SSH, kunci TOTP, dan CA sertifikat tidak ikut. Pemulihan tidak menimpa yang sudah ada, dan kunci privat yang ditempel di panel hanya dipakai selama pemulihan.

## 10. Formulir

Berlaku untuk semua formulir di panel, juga yang ada di dialog dan kartu pengaturan. Kodenya ada di satu tempat, `ui/src/features/ui/form.tsx`, dan dipakai lewat `ui/src/ui.tsx`. `ui/src/fields.guard.test.ts` memindai kode halaman dan gagal bila sebuah formulir memakai cara lain; pengecualiannya tercatat di berkas itu beserta alasannya.

- **Label** ada di atas isian dan selalu tampil. Isian yang boleh kosong diberi "(opsional)" di akhir label, atau petunjuknya berkata apa arti kosong. Contoh isi ada di placeholder dan tidak menggantikan label atau petunjuk.
- **Petunjuk** adalah satu baris di bawah isian. Isian wajib yang masih kosong mengawalinya dengan "Wajib diisi.", tanpa warna merah.
- **Isian yang salah** diberi garis merah, dan alasannya tampil merah di tempat petunjuk, bukan di bawahnya. Alasannya berkata apa yang harus diisi. Pembaca layar mendapat hal yang sama lewat `aria-invalid` dan `aria-describedby`. Pesan bawaan browser tidak dipakai, karena bahasanya mengikuti browser.
- **Kapan merah:** langsung, bila meneruskan ketikan tidak bisa membuatnya benar. Bila masih bisa (kode yang belum utuh, alamat yang belum selesai), sesudah isian ditinggalkan atau formulir dikirim. Isian kosong tidak pernah merah.
- **Jawaban server** tentang satu isian tampil di isian itu dan hilang begitu isinya diubah. Jawaban lain tampil di kotak di atas tombol, atau di catatan kartunya. Pemetaannya memakai kunci terjemahan, bukan kalimatnya.
- **Aturan isian** di panel sama dengan aturan server dan tidak lebih ketat. Server tetap memeriksa semuanya sendiri.
- **Tombol utama** mati selama ada yang kurang, dan alasannya tertulis di dekatnya: "Belum lengkap: nama, port yang benar.", "Belum ada perubahan.", atau kalimat lain yang menjelaskan. Di formulir berisi satu isian dengan tombol di sampingnya, dan saat masuk atau mengetik kata sandi ulang, baris di bawah isiannya adalah alasannya. Tombol yang mati karena sedang bekerja tidak memberi alasan; tulisannya sudah berubah, misalnya "Menyimpan…".
- **Urutan tombol:** Batal, lalu tombol utama, di kanan bawah. Di kartu yang tombolnya di kiri, tombol utama lebih dulu.
- **Jarak dan ukuran:** 4 px antara label, isian, dan petunjuk; 16 px antarisian; 24 px di tepi kartu dan dialog (16 px di ponsel). Tinggi isian dan tombol 36 px, 44 px di ponsel dan layar sentuh. Dialog lebarnya 520 px, atau 760 px untuk formulir dengan dua kolom atau isi yang lebar.
- **Tidak ada yang bergeser.** Baris di bawah isian setinggi petunjuknya yang terpanjang, juga selama teks lain tampil. Bila alasannya lebih panjang daripada petunjuk, `room` memesan tempatnya. Hanya jawaban server yang panjang yang bisa menambah satu baris.
- **Papan ketik:** dialog menaruh fokus di isian pertama (`data-autofocus`), atau di kontrol pertamanya. Enter mengirim formulir; bila ada yang kurang, tidak ada yang terkirim dan fokus pindah ke isian pertama yang perlu diisi atau diperbaiki. Jawaban server tentang satu isian juga memindahkan fokus ke sana. Di dialog konfirmasi yang meminta sebuah kata diketik ulang (`ConfirmDialog`), Enter tidak menjalankan apa pun. Esc menutup dialog, dan fokus kembali ke tombol yang membukanya.

Cara lain hanya untuk kotak cari dan penyaring (teks apa pun boleh), baris di dalam tabel (garis merah di selnya, alasannya di dekat tombol), dan editor berkas utuh (jawaban pemeriksanya banyak baris).
