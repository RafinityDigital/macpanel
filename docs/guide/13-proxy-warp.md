# Proxy dan Cloudflare WARP

Tab **Sistem, Proxy** mengatur lewat mana aplikasi di Mac keluar ke internet: langsung, atau lewat koneksi yang Anda pilih (akun atau langganan Trojan/VLESS dan sejenisnya, VPS sendiri, Tor, Cloudflare WARP, atau proxy kustom). Situs yang Anda kunjungi lalu melihat IP koneksi itu, bukan IP rumah. Ini **bukan anonimitas**: pemilik koneksi itu tetap bisa melihat lalu lintasnya.

## Kartu di panel

- **Status**: "Keluar lewat: ..." atau "Langsung, tanpa proxy", IP keluar yang terakhir diukur (disamarkan), satu sakelar **Proxy sistem macOS**, dan **Cek IP**.
- **Koneksi**: semua koneksi yang Anda punya. Satu yang dipilih. Tombol, hasil uji, dan pengaturan tiap koneksi ada di **Rincian**.
- **Perlindungan**: DNS terenkripsi.

### Proxy sistem macOS

Sakelar ini mengarahkan aplikasi yang mengikuti pengaturan proxy macOS (umumnya Chrome, Safari, dan browser Chromium lain) ke koneksi yang dipilih. **Bawaan mati.** Alamat lokal, jaringan rumah, tailnet, dan domain `.lab` dikecualikan (bypass) supaya panel dan situs lokal tetap terbuka. Pengaturan proxy lama (termasuk proxy kantor) disimpan dan dikembalikan persis saat dimatikan.

Sakelar terkunci selama belum ada koneksi yang dipilih, atau koneksi yang dipilih belum tersambung.

### Cek IP

Membandingkan IP yang terlihat situs luar tanpa proxy dan lewat koneksi yang dipilih. Alamat ditampilkan sebagian. Untuk WARP, hasilnya "tersembunyi" hanya bila IP berbeda dan WARP benar-benar aktif. Cek ini bisa dijalankan sebelum proxy sistem dinyalakan; selama sakelar mati, aplikasi tetap keluar langsung.

### Siapa yang ikut proxy sistem

Proxy sistem hanya berlaku untuk lalu lintas web (TCP) dari aplikasi yang memilih mengikutinya. Alat command-line (`curl`, `git`, `brew`, `npm`), program Go/Node, aplikasi dengan pengaturan proxy sendiri (termasuk Firefox), dan lalu lintas UDP (WebRTC, RustDesk) **tidak** ikut. Karena WebRTC tidak ikut, situs seperti whoer.net bisa tetap menampilkan IP asli.

## Koneksi: akun atau langganan, VPS sendiri, Tor, WARP, proxy kustom

Tiap koneksi hanya menyediakan satu port lokal di `127.0.0.1`. Tambahkan lewat **Tambah koneksi**.

| Koneksi | Biaya | Catatan |
|---|---|---|
| Akun atau langganan | Dari penyedia Anda | Trojan, VLESS (termasuk Reality), VMess, Shadowsocks, Hysteria2. Tempel tautan, URL langganan, atau YAML Clash. Memakai `mihomo` dari Homebrew. |
| VPS sendiri | Yang Anda punya | Mac menyambung ke VPS lewat SSH (`ssh -D`); lalu lintas keluar dengan IP VPS. Tanpa pihak ketiga. |
| Tor | Gratis | Dipasang lewat Homebrew. Lambat, IP berganti, banyak situs memblokir exit Tor, dan scan keamanan lewat Tor bisa terdeteksi sebagai serangan. Baru "siap" setelah bootstrap 100%. |
| Cloudflare WARP | Gratis | Aplikasi Cloudflare yang dipasang di Mac. Tampil di daftar hanya bila terpasang. |
| Proxy kustom | Dari Anda | HTTP, HTTPS, atau SOCKS5, boleh dengan login. |

Proxy gratis publik sengaja tidak disediakan: operatornya bisa melihat lalu lintas Anda, dan banyak yang dipasang untuk mengintip atau menyuntik konten.

- **Memilih:** tekan **Pilih** pada koneksi yang sudah tersambung. Proxy sistem yang sedang menyala langsung diarahkan ke koneksi baru.
- **Dipilih dan Dipakai:** **Dipilih** berarti koneksi itu akan dipakai begitu proxy sistem dinyalakan. **Dipakai** berarti proxy sistem sedang menyala lewat koneksi itu.
- **Uji:** keluar lewat koneksi itu dan membandingkan dengan IP langsung (disamarkan). Untuk Tor juga diverifikasi lewat `check.torproject.org`. Bila hasilnya "sama", koneksi itu tidak mengubah IP yang terlihat.
- **Proxy kustom dengan login:** login disimpan di berkas izin 600 dan dipakai oleh penerus lokal (`gost`, dipasang lewat Homebrew). Login tidak masuk ke argumen proses, ke registry, ke status yang dikirim ke panel, maupun ke container Docker.
- Yang bisa dibuktikan panel hanyalah IP keluar koneksi; panel tidak bisa memeriksa isi lalu lintas aplikasi.

### Menghapus koneksi

Semua koneksi bisa dihapus dari **Rincian**, termasuk yang dipilih.

- Selama proxy sistem menyala lewat koneksi itu, penghapusan **ditolak**, karena aplikasi akan tiba-tiba keluar dengan IP rumah. Dialognya menawarkan mematikan proxy sistem dulu.
- Setelah koneksi yang dipilih dihapus, **tidak ada** koneksi yang dipilih. Panel tidak memilihkan yang lain.
- VPS yang ditambahkan dengan panduan: kunci buatan panel dihapus dari Mac, dan dialognya menampilkan perintah untuk menghapus akun di VPS.
- VPS yang diisi manual: berkas kunci dan barisnya di `authorized_keys` VPS **tidak** dihapus. Hapus sendiri bila tidak dipakai lagi.
- Akun atau langganan: akun, password, dan URL langganannya ikut dihapus dari Mac dan tidak bisa dikembalikan.
- WARP: menghapus berarti mencopot aplikasi Cloudflare dari Mac; lihat "Pasang dan hapus WARP" di bawah.

## Akun atau langganan (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Pilih **Tambah koneksi**, jenis **Akun atau langganan**, lalu tempel salah satu:

- **Tautan akun**, satu per baris: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` atau `hy2://`.
- **Satu URL langganan.** Jawabannya boleh YAML Clash, daftar tautan, atau daftar tautan yang di-base64.
- **YAML Clash**, berkas penuh atau hanya bagian `proxies:`.

Panel menyimpannya, menjalankannya, dan menguji servernya. Satu tempelan menjadi **satu koneksi**, berapa pun servernya. Bila paket `mihomo` belum ada, koneksinya tetap tersimpan dan **Rincian** menawarkan pemasangannya.

**Memilih server.** Di **Rincian** ada daftar server dengan jenis, alamat tersamar, dan jedanya. **Otomatis** memakai yang tercepat dan pindah sendiri bila server itu mati; **Pilih** mengunci satu server. **Uji jeda semua** mengukur ulang. Mengganti server hanya memutus sambungan lewat koneksi itu.

**Langganan.** **Perbarui langganan** mengunduh daftar terbaru; panel tidak memperbaruinya sendiri. Daftar lama tetap dipakai bila unduhan gagal atau isinya kosong. Kuota dan masa berlaku tampil bila penyedia mengirimnya.

**Sertifikat.** Sertifikat server selalu diperiksa. Bila akun meminta sebaliknya (`allowInsecure`, `skip-cert-verify`), panel berhenti dan bertanya dulu. Untuk server bersertifikat sendiri, sertakan sidik jarinya (SHA-256, 64 angka heksadesimal): `fingerprint` di YAML, atau `pcs=` di tautan Trojan/VLESS dan `pinSHA256=` di tautan Hysteria2. Dengan sidik jari, hanya sertifikat itu yang diterima.

**Yang diambil dari langganan hanya daftar servernya**, dengan isian yang dikenal. Aturan, DNS, TUN, skrip, dan pengaturan lain diabaikan. Server yang menunjuk ke Mac ini ditolak; alamat jaringan pribadi atau tailnet hanya diterima dari akun yang Anda tempel sendiri. Langganan harus https, kecuali Anda menyetujui http. Batasnya 600 server dan 5 MB.

**Rahasia.** Akun dan URL langganan disimpan di berkas izin 600, tidak ditampilkan lagi, dan tidak masuk argumen proses, log, atau catatan aktivitas. Panel hanya menampilkan nama server, jenis, dan alamat tersamar.

**Bila gagal tersambung**, alasannya tampil di koneksi itu. Sebagian protokol tidak memberi tahu bahwa password salah: server hanya memutus sambungan, dan panel menuliskannya apa adanya.

Penyedia akun bisa melihat situs mana yang Anda tuju. Hanya lalu lintas web (TCP) yang lewat; UDP tidak.

## Menambah VPS sendiri

Pilih **Tambah koneksi**, jenis **VPS saya sendiri**, **Dengan panduan**:

1. **Alamat.** Isi nama, host, dan port SSH. Panel membuat kunci khusus di `~/.ssh/macpanel_proxy_<nama>`; berkas yang sudah ada tidak pernah ditimpa.
2. **Perintah.** Salin satu perintah yang ditampilkan dan tempel di terminal VPS (bash atau zsh). Perintah itu tidak mengunduh apa pun dan aman dijalankan ulang.
3. **Hasil.** Tempel baris yang diawali `MACPANEL-PROXY` ke panel. Panel memindai sendiri kunci host VPS; bila sidik jarinya berbeda, tidak ada yang disimpan. Bila cocok, koneksi disimpan, dijalankan, dan diuji.

Penyiapan yang belum selesai tetap tampil di kartu Koneksi dengan tombol **Lanjutkan** dan **Batalkan**. Bila perintahnya sudah dijalankan di VPS, salin perintah pembatalan dari dialog Batalkan sebelum melanjutkan; sesudahnya panel tidak menyimpannya lagi.

**Isi manual** tetap ada untuk akun dan kunci yang sudah Anda siapkan sendiri. Kunci privat harus di `~/.ssh` dengan izin 600 dan tanpa passphrase; hanya `ssh` dan `ssh-keygen` yang membacanya.

Kunci host VPS **dipin**: panel menolak VPS yang sidik jarinya berbeda, dan `ssh` berjalan dengan `StrictHostKeyChecking=yes` serta berkas `known_hosts` khusus.

**Pengaman di VPS.** Perintah itu membuat akun `macpanel-proxy` (tanpa sudo, password, atau shell) dan tabel nftables sendiri yang hanya berlaku untuk akun itu: loopback, alamat VPS sendiri, jaringan pribadi, tailnet, dan metadata cloud ditolak; DNS ke resolver VPS boleh. Firewall lain dan `sshd_config` tidak diubah; bila `AllowUsers` atau pengaturan sshd lain menghalangi, Anda hanya diberi tahu. Tanpa nftables, systemd, atau kunci host ED25519, perintah berhenti sebelum mengubah apa pun. Perintah pembatalannya ada di panduan dan di dialog hapus. Yang tidak dibatasi: IP publik VPS di balik NAT bila host yang Anda isi bukan IP publik itu, dan soket Unix di VPS bagi pemegang berkas kunci.

**Status.** IP keluar, negara, jeda, dan "Akses internal VPS" hanya diukur sesudah tersambung atau saat Anda menekan **Uji**. Waktu putus ditulis "sebelum ..." bila tidak ada yang mengamati saat itu. Bila gagal tersambung, alasannya tampil di koneksi itu.

## Cloudflare WARP

Mode, alamat proxy, sambung, putus, dan hapus WARP ada di **Rincian** baris Cloudflare WARP. IP Cloudflare dipakai bersama dan sering dikenali sebagai WARP.

### Kenapa mode Proxy

WARP punya dua cara kerja. Mode **terowongan penuh** mengambil alih rute dan DNS seluruh komputer. Bila komputer juga memakai Tailscale, keduanya bertabrakan: Tailscale kehilangan UDP dan menjadi offline, sehingga akses jarak jauh (termasuk RustDesk lewat alamat Tailscale) ikut putus. Mode **Proxy** hanya membuat terowongan untuk aplikasi yang diarahkan ke proxy SOCKS5 lokal, tanpa menyentuh rute atau DNS sistem, jadi Tailscale tetap normal.

Karena itu panel dan `lab` **menolak** mode terowongan penuh (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`). Mode yang diizinkan: `proxy` (disarankan), `doh`, `dot` (dua terakhir hanya DNS, IP tidak disembunyikan).

### Pasang dan hapus WARP

Bila WARP belum terpasang, pilih **Tambah koneksi**, jenis **Cloudflare WARP**. Panel mengunduh paket resmi Cloudflare lewat Homebrew (checksum diperiksa), memeriksa bahwa tanda tangannya dari Cloudflare, memasangnya dengan installer macOS, mendaftar, dan mengatur mode **Proxy**. WARP sengaja **belum disambungkan**: instalasi baru bawaannya terowongan penuh yang memutus Tailscale, jadi mode Proxy dipasang lebih dulu dan menyambung adalah langkah terpisah.

- Pemasangan butuh password login Mac **sekali**. Panel meneruskannya lewat stdin ke satu perintah tetap, tidak menyimpan atau mencatatnya, menyamarkannya dari keluaran, dan membatasi percobaan salah (5 kali per 10 menit, bersama dengan helper firewall).
- macOS bisa meminta persetujuan ekstensi jaringan di Pengaturan Sistem. Itu harus Anda setujui sendiri di layar; panel tidak bisa melakukannya.
- **Hapus** (ketik ulang `warp`) memutus WARP, menghapus registrasi, lalu mencopot aplikasi lewat penghapus resmi Cloudflare. Ditolak selama proxy sistem menyala lewat WARP. Pendaftaran baru dibuat bila dipasang lagi.

## Penjaga otomatis

Proxy sistem yang menunjuk ke koneksi mati akan memutus internet di aplikasi yang mengikutinya. Karena itu, saat proxy sistem menyala, sebuah LaunchAgent kecil memeriksa koneksi yang dipilih tiap beberapa detik, apa pun jenisnya. Gangguan beberapa detik diabaikan; penjaga baru bertindak bila koneksi tidak melayani **45 detik berturut-turut**: proxy sistem dimatikan dan pengaturan lama dikembalikan, jadi aplikasi keluar langsung dengan IP rumah.

Untuk akun atau langganan, "melayani" berarti server yang dipakai menjawab uji kecil lewat koneksi itu, bukan hanya port lokalnya terbuka. Dalam mode Otomatis, server lain dicoba dulu.

Penjaga tetap berjalan, dan begitu koneksi melayani stabil **30 detik** proxy sistem dinyalakan lagi otomatis (paling lama 12 jam, setelah itu nyalakan sendiri dari kartu Status). Nyala ulang otomatis dibatalkan bila Anda mematikan proxy sistem sendiri, memutus WARP saat WARP yang dipilih, atau menghapus koneksi yang dipilih.

Selama proxy dimatikan penjaga, peringatan muncul di lonceng semua halaman. Setelah menyala lagi, kartu Status menampilkan rentang waktu matinya selama 6 jam. Aplikasi yang sudah terbuka selama proxy mati, terutama browser, bisa tetap memakai koneksi langsung: tutup lalu buka lagi aplikasinya. Kejadian tercatat di `~/Library/Logs/macminiops-warp-guard.log` (hanya kejadian, tidak ada baris rutin).

## DNS terenkripsi

Menyembunyikan IP belum cukup bila DNS masih bocor. DNS biasa (port 53) tidak terenkripsi, dan sebagian operator jaringan **mencegatnya lalu mengalihkannya ke resolver mereka sendiri**, bahkan saat komputer bertanya ke `1.1.1.1`. Akibatnya situs pemeriksa bisa menampilkan resolver ISP, walau IP web sudah berubah. Mode `proxy` WARP, misalnya, menyelesaikan nama situs lewat resolver sistem, jadi nama itu ikut dicegat.

Bagian **DNS terenkripsi** di kartu Perlindungan memasang rantai lokal: resolver macOS, lalu dnsmasq, lalu `dnscrypt-proxy` yang berbicara DNS-over-HTTPS ke penyedia pilihan (Cloudflare, Quad9, atau Google). DoH tidak bisa dibelokkan seperti DNS biasa.

- **Menyalakan:** tekan **Nyalakan DNS terenkripsi**, pilih penyedia, lalu ketik password login Mac. Password dipakai sekali untuk satu langkah `sudo` (memulai ulang dnsmasq) dan tidak disimpan. Panel memasang `dnscrypt-proxy` lewat Homebrew bila belum ada.
- **Aman dari salah pasang:** DNS sistem baru diganti setelah rantai terbukti menjawab dan nama `*.lab` tetap terjawab. Bila ada tahap yang gagal, semua diurungkan dan DNS sistem tidak disentuh.
- **Penjaga dan cadangan:** dnsmasq mencoba DoH lebih dulu dan hanya jatuh ke DNS biasa penyedia yang sama bila DoH tidak menjawab (mis. setelah reboot, sebelum login, saat agen DoH belum berjalan), supaya internet dan Tailscale tidak putus. Bila seluruh rantai mati, DNS sistem dikembalikan otomatis ke nilai semula dalam hitungan detik. Selama jalur cadangan dipakai, DNS tidak terenkripsi dan kartu menampilkan "Menyala, tidak menjawab".
- **Mematikan:** satu tombol, tanpa password. DNS tiap layanan jaringan dikembalikan persis seperti semula (termasuk "otomatis").
- **Uji pencegatan:** membandingkan resolver yang terlihat situs luar lewat DNS biasa dan lewat DoH. Berbeda berarti DNS Anda dicegat. Bila salah satu jalur tidak menjawab, hasilnya "belum bisa disimpulkan", bukan tebakan.

Batas yang perlu diketahui: operator tetap bisa melihat bahwa Anda memakai DNS terenkripsi, hanya namanya yang tidak terbaca; penyedia DoH yang Anda pilih bisa melihat nama yang dicari; dan dnsmasq yang sudah ada kini juga meneruskan nama non-`.lab` ke DoH bagi perangkat yang memakainya sebagai DNS lewat tailnet. Situs uji bisa menampilkan resolver lama beberapa saat karena cache.

## Aplikasi Docker (lewat terminal)

Container Docker tidak mengikuti proxy sistem. Tab Proxy tidak lagi punya kartu untuk ini; bila sebuah aplikasi masih diarahkan ke proxy dari panel, tab menampilkan pemberitahuan dengan tombol untuk mematikannya. Selebihnya lewat `lab warp app status | on | off`, yang memakai koneksi yang dipilih.

- **Aplikasi katalog yang mendukung proxy** (saat ini ScopeWeaver): `lab` menulis alamat `socks5://host.docker.internal:<port>` ke pengaturan aplikasi lalu memulai ulang container-nya. Proxy yang Anda pasang sendiri disimpan dan dikembalikan persis saat dimatikan.
- **Proyek Docker Compose lain:** file compose Anda **tidak diubah**. `lab` membuat file tambahan di `~/.config/macminiops/warp-compose/<proyek>.yaml` berisi variabel proxy dan membuat ulang service yang berjalan. Data di volume aman; data yang hanya ada di dalam container hilang. Mematikan menghapus file itu dan membuat ulang service dengan file asli. Proyek di luar folder home Anda, atau berupa symlink, ditolak.
- Menyalakan hanya bisa bila koneksi yang dipilih melayani dan **terjangkau dari dalam container**; `lab` mengujinya dulu.
- Setelah berganti koneksi, aplikasi yang sudah menyala masih memakai koneksi lama; matikan lalu nyalakan lagi.
- Yang terbukti hanya pengaturannya terpasang dan proxy terjangkau. Sebagian aplikasi mengabaikan variabel proxy.

## Dari terminal

```
lab warp sysproxy on | off | status     # proxy sistem lewat koneksi yang dipilih
lab warp ip                             # IP langsung vs lewat koneksi yang dipilih (disamarkan)
lab egress status                       # semua koneksi; active: null = tidak ada yang dipilih
lab egress add tor | ssh | custom ...   # daftarkan koneksi (belum dijalankan)
lab egress add proxy --id <nama> < akun.yaml                 # akun, URL langganan, atau YAML Clash dari stdin
    [--tls ask|verify|insecure] [--allow-http]               # bawaan ask: berhenti bila akun minta sertifikat tidak diperiksa
lab egress start | stop | remove | use | test <koneksi>
lab egress servers | delay | refresh <koneksi>               # daftar server, uji jeda semua, perbarui langganan
lab egress pick <koneksi> <kunci|nama server|auto>
lab egress install-tool tor | custom | proxy   # pasang tor, gost, atau mihomo lewat Homebrew
lab egress vps prepare <nama> --host <host> [--ssh-port N]   # buat kunci khusus
lab egress vps script <nama> [--undo] [--lang id|en]         # perintah untuk VPS
lab egress vps finish <nama> '<baris hasil>'                 # cocokkan, simpan, jalankan, uji
lab egress vps cancel <nama>                                 # batalkan penyiapan
lab warp status                         # status gabungan (JSON)
lab warp connect | disconnect
lab warp mode proxy                     # proxy | doh | dot; mode terowongan penuh ditolak
lab warp install | uninstall [--password-stdin] [--dry-run]
lab warp app status                     # aplikasi Docker yang mendukung proxy
lab warp app on | off <aplikasi|proyek-compose>
lab doh status | on | off | test
```
