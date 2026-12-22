# Proxy dan Cloudflare WARP

Tab **Sistem, Proxy** mengatur Cloudflare WARP untuk menyembunyikan IP rumah dari situs yang Anda kunjungi. IP yang terlihat berubah menjadi IP Cloudflare. Ini **bukan anonimitas**: IP Cloudflare dipakai bersama dan sering dikenali sebagai WARP, dan Cloudflare tetap melihat lalu lintasnya.

## Kenapa mode Proxy

WARP punya dua cara kerja. Mode **terowongan penuh** mengambil alih rute dan DNS seluruh komputer. Bila komputer juga memakai Tailscale, keduanya bertabrakan: Tailscale kehilangan UDP dan menjadi offline, sehingga akses jarak jauh (termasuk RustDesk lewat alamat Tailscale) ikut putus. Mode **Proxy** hanya membuat terowongan untuk aplikasi yang diarahkan ke proxy SOCKS5 lokal, tanpa menyentuh rute atau DNS sistem, jadi Tailscale tetap normal.

Karena itu panel dan `lab` **menolak** mode terowongan penuh (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`). Mode yang diizinkan: `proxy` (disarankan), `doh`, `dot` (dua terakhir hanya DNS, IP tidak disembunyikan).

## Kartu di panel

- **Cloudflare WARP**: status, tombol sambung dan putus, pilihan mode, dan alamat proxy (`socks5://127.0.0.1:<port>`).
- **Proxy sistem macOS**: sakelar yang mengarahkan aplikasi yang mengikuti pengaturan proxy macOS (umumnya Chrome, Safari, dan browser Chromium lain) ke WARP tanpa mengatur satu per satu. **Bawaan mati.** Alamat lokal, jaringan rumah, tailnet, dan domain `.lab` dikecualikan (bypass) supaya panel dan situs lokal tetap terbuka. Pengaturan proxy lama (termasuk proxy kantor) disimpan dan dikembalikan persis saat dimatikan.
- **Cek IP keluar**: membandingkan IP yang terlihat situs luar tanpa proxy dan lewat proxy WARP. Alamat ditampilkan sebagian dan hasilnya hanya "tersembunyi" bila IP berbeda dan WARP benar-benar aktif.

### Siapa yang ikut proxy sistem

Proxy sistem hanya berlaku untuk lalu lintas web (TCP) dari aplikasi yang memilih mengikutinya. Alat command-line (`curl`, `git`, `brew`, `npm`), program Go/Node, aplikasi dengan pengaturan proxy sendiri, dan lalu lintas UDP (WebRTC, RustDesk) **tidak** ikut; arahkan manual ke alamat proxy di kartu WARP. Karena WebRTC tidak ikut, situs seperti whoer.net bisa tetap menampilkan IP asli. Membawa semua aplikasi lewat WARP butuh mode WARP penuh, yang memutus Tailscale.

## Sumber proxy: WARP, Tor, VPS sendiri, proxy kustom

Kartu **Sumber proxy** (paling atas di tab Proxy) memilih dari mana IP keluar berasal. Tiap sumber hanya menyediakan satu port lokal di `127.0.0.1`; sumber yang **aktif** dipakai oleh proxy sistem macOS dan sakelar proxy aplikasi Docker.

| Sumber | Biaya | Catatan |
|---|---|---|
| WARP | Gratis | Bawaan. |
| Tor | Gratis | Dipasang lewat Homebrew. Lambat, IP berganti, banyak situs memblokir exit Tor, dan scan keamanan lewat Tor bisa terdeteksi sebagai serangan. Baru "siap" setelah bootstrap 100%. |
| VPS sendiri | Yang Anda punya | Mac menyambung ke VPS lewat SSH (`ssh -D`); lalu lintas keluar dengan IP VPS. Tanpa pihak ketiga. |
| Proxy kustom | Dari Anda | HTTP, HTTPS, atau SOCKS5, boleh dengan login. |

Proxy gratis publik sengaja tidak disediakan: operatornya bisa melihat lalu lintas Anda, dan banyak yang dipasang untuk mengintip atau menyuntik konten.

- **VPS sendiri:** paling mudah lewat panduan; lihat "Menambah VPS sendiri" di bawah. Kunci privat harus di `~/.ssh` dengan izin 600 dan tanpa passphrase; hanya `ssh` dan `ssh-keygen` yang membacanya. Kunci host VPS **dipin**: panel menolak VPS yang sidik jarinya berbeda, dan `ssh` berjalan dengan `StrictHostKeyChecking=yes` serta berkas `known_hosts` khusus.
- **Proxy kustom dengan login:** login disimpan di berkas izin 600 dan dipakai oleh penerus lokal (`gost`, dipasang lewat Homebrew). Login tidak masuk ke argumen proses, ke registry, ke status yang dikirim ke panel, maupun ke container Docker.
- **Uji:** tombol Uji keluar lewat sumber itu dan membandingkan dengan IP langsung (disamarkan). Untuk Tor juga diverifikasi lewat `check.torproject.org`. Bila hasilnya "sama", sumber itu tidak mengubah IP yang terlihat.
- **Berganti sumber aktif:** proxy sistem yang sedang menyala langsung diarahkan ke sumber baru. Sakelar Docker yang sudah menyala masih memakai sumber lama; matikan lalu nyalakan lagi untuk memindahkannya. Sumber aktif tidak bisa dihapus.
- **Status dan pemakaian terpisah:** chip **Dipakai** menandai sumber aktif, terpisah dari keadaan sumbernya (WARP: Tersambung/Terputus; lainnya: Siap/Berhenti). Baris WARP punya tombol **Sambungkan/Putuskan**; tombol **Pakai** tidak tampil pada sumber yang sedang dipakai.
- **Penjaga:** bila sumber aktif berhenti melayani, proxy sistem dimatikan otomatis supaya internet tidak ikut mati (berlaku untuk semua sumber, bukan hanya WARP).
- Yang bisa dibuktikan panel hanyalah IP keluar sumber; panel tidak bisa memeriksa isi lalu lintas aplikasi.

## Menambah VPS sendiri

Pilih **Tambah sumber**, jenis **VPS saya sendiri**, **Dengan panduan**:

1. **Alamat.** Isi nama, host, dan port SSH. Panel membuat kunci khusus di `~/.ssh/macpanel_proxy_<nama>`; berkas yang sudah ada tidak pernah ditimpa.
2. **Perintah.** Salin satu perintah yang ditampilkan dan tempel di terminal VPS (bash atau zsh). Perintah itu tidak mengunduh apa pun dan aman dijalankan ulang.
3. **Hasil.** Tempel baris yang diawali `MACPANEL-PROXY` ke panel. Panel memindai sendiri kunci host VPS; bila sidik jarinya berbeda, tidak ada yang disimpan. Bila cocok, sumber disimpan, dijalankan, dan diuji.

**Isi manual** tetap ada untuk akun dan kunci yang sudah Anda siapkan sendiri.

**Pengaman di VPS.** Perintah itu membuat akun `macpanel-proxy` (tanpa sudo, password, atau shell) dan tabel nftables sendiri yang hanya berlaku untuk akun itu: loopback, alamat VPS sendiri, jaringan pribadi, tailnet, dan metadata cloud ditolak; DNS ke resolver VPS boleh. Firewall lain dan `sshd_config` tidak diubah; bila `AllowUsers` atau pengaturan sshd lain menghalangi, Anda hanya diberi tahu. Tanpa nftables, systemd, atau kunci host ED25519, perintah berhenti sebelum mengubah apa pun. Perintah pembatalannya ada di panduan dan di dialog hapus. Yang tidak dibatasi: IP publik VPS di balik NAT bila host yang Anda isi bukan IP publik itu, dan soket Unix di VPS bagi pemegang berkas kunci.

**Status.** IP keluar, negara, jeda, dan "Akses internal VPS" hanya diukur sesudah tersambung atau saat Anda menekan **Uji**. Waktu putus ditulis "sebelum ..." bila tidak ada yang mengamati saat itu. Bila gagal tersambung, alasannya tampil di sumber itu.

## Aplikasi Docker

Kartu **Aplikasi Docker** mendeteksi sendiri apa yang ada di mesin: aplikasi katalog yang terpasang dan mendukung proxy (saat ini ScopeWeaver) serta proyek Compose yang sedang berjalan. Aplikasi yang sudah dihapus tidak ditampilkan; bila Docker mati, kartu menyebutkannya karena tidak ada yang bisa dideteksi. Daftar yang panjang punya kotak cari dan tombol halaman (5 baris per halaman). Sakelarnya mengarahkan lalu lintas aplikasi ke target lewat proxy WARP supaya IP rumah tidak terlihat. Aplikasi seperti ini sering sengaja mengabaikan variabel lingkungan `HTTP_PROXY` dan punya pengaturan proxy sendiri; panel menulis pengaturan itu di database aplikasi lalu merestart container-nya. Nilainya selalu `socks5://host.docker.internal:<port>` (alamat Mac dari dalam container), dan hanya nilai itu yang bisa ditulis panel.

- Sakelar hanya bisa dinyalakan bila WARP tersambung dalam mode Proxy dan proxy itu **terjangkau dari dalam container**; panel mengujinya dulu.
- Proxy yang sudah Anda pasang sendiri di aplikasi disimpan dan dikembalikan persis saat sakelar dimatikan. Mematikan sakelar tidak menyentuh proxy yang bukan milik panel.
- Yang bisa dibuktikan panel: pengaturan tersimpan, aplikasi berjalan lagi, dan proxy terjangkau dari container. Panel **tidak** bisa memeriksa isi lalu lintas aplikasi, jadi tampilan "lewat proxy WARP" berarti pengaturannya terpasang, bukan hasil pengukuran lalu lintas.
- Panggilan aplikasi ke layanan lokal (misalnya model bahasa di Mac) tidak ikut dipindahkan.

### Proyek Docker lain (terdeteksi otomatis)

Kartu yang sama juga menampilkan proyek Docker Compose yang **tidak** dipasang lewat panel. Daftarnya dibaca dari label container di Docker, bukan dari daftar tetap, dan ditandai "Dari luar panel". Sakelarnya memberi service yang sedang berjalan variabel proxy (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`, dan `NO_PROXY` untuk alamat lokal), karena port proxy WARP melayani HTTP dan SOCKS5.

- File compose Anda **tidak diubah**. Panel membuat satu file tambahan di `~/.config/macminiops/warp-compose/<proyek>.yaml` dan menjalankan `docker compose up -d` untuk service yang berjalan dengan kedua file. Mematikan sakelar menghapus file itu dan membuat ulang service dengan file asli saja, jadi proxy lama milik Anda kembali persis.
- Container **dibuat ulang**. Data di volume aman; data yang hanya ada di dalam container (tanpa volume) hilang. Karena itu menyalakan meminta Anda mengetik nama proyek.
- Hanya aplikasi yang membaca variabel proxy yang ikut; sebagian aplikasi sengaja mengabaikannya.
- Bila Anda menjalankan `docker compose up` sendiri tanpa file tambahan itu, proxy tidak ikut; status di kartu mengikuti kenyataan di container.
- Proyek yang file compose-nya di luar folder home Anda, atau berupa symlink, ditolak.

## Pasang dan hapus WARP dari panel

Bila WARP belum terpasang, kartu WARP menampilkan formulir **Pasang WARP**. Panel mengunduh paket resmi Cloudflare lewat Homebrew (checksum diperiksa), memeriksa bahwa tanda tangannya dari Cloudflare, memasangnya dengan installer macOS, mendaftar, dan mengatur mode **Proxy**. WARP sengaja **belum disambungkan**: instalasi baru bawaannya terowongan penuh yang memutus Tailscale, jadi mode Proxy dipasang lebih dulu dan menyambung adalah langkah terpisah.

- Pemasangan butuh password login Mac **sekali**. Panel meneruskannya lewat stdin ke satu perintah tetap, tidak menyimpan atau mencatatnya, menyamarkannya dari keluaran, dan membatasi percobaan salah (5 kali per 10 menit, bersama dengan helper firewall).
- macOS bisa meminta persetujuan ekstensi jaringan di Pengaturan Sistem. Itu harus Anda setujui sendiri di layar; panel tidak bisa melakukannya.
- **Hapus WARP** (ketik ulang `warp`) mengembalikan proxy sistem, memutus WARP, menghapus registrasi, lalu mencopot aplikasi lewat penghapus resmi Cloudflare. Pendaftaran baru dibuat bila dipasang lagi.

## Penjaga otomatis

Proxy sistem yang menunjuk ke WARP yang mati akan memutus internet di aplikasi yang mengikutinya. Karena itu, saat proxy sistem menyala, sebuah LaunchAgent kecil memeriksa proxy WARP tiap beberapa detik. Proxy lokal WARP kadang menolak koneksi beberapa detik lalu pulih sendiri, jadi penjaga baru bertindak bila WARP tidak melayani **45 detik berturut-turut**: proxy sistem dimatikan dan pengaturan lama dikembalikan. Penjaga tetap berjalan, dan begitu WARP melayani stabil **30 detik** proxy sistem dinyalakan lagi otomatis (paling lama 12 jam, setelah itu penjaga berhenti). Bila Anda mematikan proxy sistem sendiri, atau memutus WARP lewat panel atau `lab`, nyala ulang otomatis dibatalkan. Kejadian tercatat di `~/Library/Logs/macminiops-warp-guard.log` (hanya kejadian, tidak ada baris rutin).

## Dari terminal

```
lab warp status                  # status gabungan (JSON)
lab warp connect | disconnect
lab warp mode proxy              # proxy | doh | dot; mode terowongan penuh ditolak
lab warp ip                      # IP keluar langsung vs lewat proxy (disamarkan)
lab warp sysproxy on | off | status
lab warp app status              # aplikasi Docker yang mendukung proxy
lab warp app on | off <aplikasi|proyek-compose>
lab warp install | uninstall [--password-stdin] [--dry-run]
lab egress status                       # semua sumber proxy dan mana yang aktif
lab egress add tor | ssh | custom ...   # daftarkan sumber (belum dijalankan)
lab egress start | stop | remove | use | test <sumber>
lab egress install-tool tor | custom    # pasang tor atau gost lewat Homebrew
lab egress vps prepare <nama> --host <host> [--ssh-port N]   # buat kunci khusus
lab egress vps script <nama> [--undo] [--lang id|en]         # perintah untuk VPS
lab egress vps finish <nama> '<baris hasil>'                 # cocokkan, simpan, jalankan, uji
lab egress vps cancel <nama>                                 # buang penyiapan
```

## Batas yang perlu diketahui

- Firefox dan aplikasi yang punya pengaturan proxy sendiri tidak mengikuti proxy sistem; arahkan manual ke alamat proxy di kartu.
- Proxy sistem hanya berlaku untuk lalu lintas yang menghormati pengaturan macOS. Aplikasi yang membuka koneksi langsung tidak ikut.
- Penghematan data dan kecepatan WARP bergantung pada jaringan Anda; panel tidak mengukurnya.

## DNS terenkripsi

Menyembunyikan IP belum cukup bila DNS masih bocor. DNS biasa (port 53) tidak terenkripsi, dan sebagian operator jaringan **mencegatnya lalu mengalihkannya ke resolver mereka sendiri**, bahkan saat komputer bertanya ke `1.1.1.1`. Akibatnya situs pemeriksa masih menampilkan resolver ISP, walau IP web sudah lewat WARP. Mode `proxy` WARP menyelesaikan nama situs lewat resolver sistem, jadi nama itu ikut dicegat.

Kartu **DNS terenkripsi** (paling bawah di tab Proxy) memasang rantai lokal: resolver macOS, lalu dnsmasq, lalu `dnscrypt-proxy` yang berbicara DNS-over-HTTPS ke penyedia pilihan (Cloudflare, Quad9, atau Google). DoH tidak bisa dibelokkan seperti DNS biasa.

- **Menyalakan:** pilih penyedia, ketik password login Mac di panel, tekan **Nyalakan**. Password dipakai sekali untuk satu langkah `sudo` (memulai ulang dnsmasq) dan tidak disimpan. Panel memasang `dnscrypt-proxy` lewat Homebrew bila belum ada.
- **Aman dari salah pasang:** DNS sistem baru diganti setelah rantai terbukti menjawab dan nama `*.lab` tetap terjawab. Bila ada tahap yang gagal, semua diurungkan dan DNS sistem tidak disentuh.
- **Penjaga dan cadangan:** dnsmasq mencoba DoH lebih dulu dan hanya jatuh ke DNS biasa penyedia yang sama bila DoH tidak menjawab (mis. setelah reboot, sebelum login, saat agen DoH belum berjalan), supaya internet dan Tailscale tidak putus. Bila seluruh rantai mati, DNS sistem dikembalikan otomatis ke nilai semula dalam hitungan detik. Selama jalur cadangan dipakai, DNS tidak terenkripsi dan kartu menampilkan "Menyala, tidak menjawab".
- **Mematikan:** satu tombol, tanpa password. DNS tiap layanan jaringan dikembalikan persis seperti semula (termasuk "otomatis").
- **Uji pencegatan:** membandingkan resolver yang terlihat situs luar lewat DNS biasa dan lewat DoH. Berbeda berarti DNS Anda dicegat. Bila salah satu jalur tidak menjawab, hasilnya "belum bisa disimpulkan", bukan tebakan.

Batas yang perlu diketahui: operator tetap bisa melihat bahwa Anda memakai DNS terenkripsi, hanya namanya yang tidak terbaca; penyedia DoH yang Anda pilih bisa melihat nama yang dicari; dan dnsmasq yang sudah ada kini juga meneruskan nama non-`.lab` ke DoH bagi perangkat yang memakainya sebagai DNS lewat tailnet. Situs uji bisa menampilkan resolver lama beberapa saat karena cache. Dari terminal: `lab doh status`, `lab doh on`, `lab doh off`, `lab doh test`.

Bila penjaga mematikan proxy sistem karena WARP berhenti menjawab, peringatan muncul di lonceng peringatan semua halaman sampai proxy menyala lagi. Setelah menyala lagi, kartu Proxy sistem menampilkan rentang waktu matinya selama 6 jam. Aplikasi yang sudah terbuka selama proxy mati, terutama browser, bisa tetap memakai koneksi langsung: tutup lalu buka lagi aplikasinya. Penjaga berhenti mencoba setelah 12 jam; sesudah itu nyalakan proxy dari kartu ini.
