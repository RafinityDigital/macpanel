# Proxy dan Cloudflare WARP

Tab **Sistem > Proxy** mengatur lewat mana aplikasi di Mac keluar ke internet: langsung, atau lewat koneksi yang Anda pilih (akun atau langganan Trojan/VLESS dan sejenisnya, Tor, Cloudflare WARP, atau proxy kustom). Situs yang Anda kunjungi lalu melihat IP koneksi itu. Ini **bukan anonimitas**: pemilik koneksi itu tetap bisa melihat lalu lintasnya.

## Kartu di panel

- **Status**: "Keluar lewat: ..." atau "Langsung, tanpa proxy", IP keluar yang terakhir diukur (disamarkan; hasil yang lebih lama dari 15 menit tidak ditampilkan), satu sakelar **Proxy**, pilihan aplikasi mana yang ikut, dan **Cek IP**.
- **Koneksi**: semua koneksi yang Anda punya. Satu yang dipilih. Tombol, hasil uji, dan pengaturan tiap koneksi ada di **Rincian**.
- **Perlindungan**: mode ketat dan WebRTC di browser, serta satu baris keadaan DNS terenkripsi dengan tautan ke tab DNS.

### Dua cakupan: sebagian atau semua aplikasi

Di bawah sakelar ada satu pilihan, **Aplikasi yang lewat proxy**. Memilih saja belum mengubah apa pun.

| | Aplikasi yang mengikuti proxy macOS | Semua aplikasi |
|---|---|---|
| Yang ikut | Umumnya Chrome, Safari, dan aplikasi Mac | Juga alat terminal, Go/Node, dan aplikasi dengan pengaturan sendiri |
| Yang tidak ikut | Alat terminal, UDP, panggilan video | Tailscale, jaringan rumah, situs `.lab` (sengaja langsung) |
| UDP ke internet | Tetap langsung | Ikut lewat koneksi bila terbukti membawanya, selain itu ditutup |
| Persiapan | Tidak ada | Sekali, dengan kata sandi login Mac |

Hanya satu cakupan yang berlaku. Bila **Semua aplikasi** menyala, ia yang menentukan. Mematikan sakelar **Proxy** mematikan keduanya. Lihat "Semua aplikasi" di bawah.

### Proxy sistem macOS

Pada cakupan pertama, sakelar mengarahkan aplikasi yang mengikuti pengaturan proxy macOS (umumnya Chrome, Safari, dan browser Chromium lain) ke koneksi yang dipilih. **Bawaan mati.** Alamat lokal, jaringan rumah, Tailscale, dan domain `.lab` dikecualikan (bypass) supaya panel dan situs lokal tetap terbuka. Pengaturan proxy lama (termasuk proxy kantor) disimpan dan dikembalikan persis saat dimatikan.

Sakelar terkunci selama belum ada koneksi yang dipilih, atau koneksi yang dipilih belum tersambung.

### Cek IP

Membandingkan IP yang terlihat situs luar tanpa proxy dan lewat koneksi yang dipilih. Alamat ditampilkan sebagian. Untuk WARP, hasilnya "IP berubah" hanya bila IP berbeda dan WARP benar-benar aktif. **IP tanpa proxy belum tentu IP rumah**: bila router memakai VPN sendiri, itulah yang terukur. Cek ini bisa dijalankan sebelum proxy sistem dinyalakan; selama sakelar mati, aplikasi tetap keluar langsung.

### Siapa yang ikut proxy sistem

Proxy sistem hanya berlaku untuk lalu lintas web (TCP) dari aplikasi yang memilih mengikutinya. Alat command-line (`curl`, `git`, `brew`, `npm`), program Go/Node, aplikasi dengan pengaturan proxy sendiri (misalnya Firefox bila proxy-nya diatur di dalam Firefox), dan lalu lintas UDP (WebRTC, game, layar jarak jauh) **tidak** ikut. Karena WebRTC tidak ikut, situs seperti whoer.net bisa tetap menampilkan IP tanpa proxy; lihat "WebRTC di browser" di bawah.

## Koneksi: akun atau langganan, Tor, WARP, proxy kustom

Tiap koneksi hanya menyediakan satu port lokal di `127.0.0.1`. Tambahkan lewat **Tambah koneksi**.

| Koneksi | Biaya | Catatan |
|---|---|---|
| Akun atau langganan | Dari penyedia Anda | Trojan, VLESS (termasuk Reality), VMess, Shadowsocks, Hysteria2. Tempel tautan, URL langganan, atau YAML Clash. Memakai `mihomo` dari Homebrew. |
| Tor | Gratis | Dipasang lewat Homebrew. Lambat, IP berganti, banyak situs memblokir exit Tor, dan scan keamanan lewat Tor bisa terdeteksi sebagai serangan. Baru "siap" setelah bootstrap 100%. |
| Cloudflare WARP | Gratis | Aplikasi Cloudflare yang dipasang di Mac. Tampil di daftar hanya bila terpasang. |
| Proxy kustom | Dari Anda | HTTP, HTTPS, atau SOCKS5, boleh dengan login. |

Proxy gratis publik sengaja tidak disediakan: operatornya bisa melihat lalu lintas Anda, dan banyak yang dipasang untuk mengintip atau menyuntik konten.

- **Memilih:** tekan **Pilih** pada koneksi yang sudah tersambung. Selama proxy menyala, koneksi baru diuji dulu. Bila tidak sampai ke internet, koneksi lama tetap dipakai. Koneksi yang sedang dipakai tidak bisa dihentikan atau dihapus.
- **Satu keadaan per koneksi:** **Siap** berarti tersambung dan bisa dipilih. **Dipilih** berarti akan dipakai begitu proxy sistem dinyalakan. **Dipakai** berarti lalu lintas memang sedang lewat koneksi itu. **IP tidak berubah** berarti IP keluarnya sama dengan IP tanpa proxy, jadi koneksi itu tidak mengubah IP Anda; Status menuliskannya juga. Salah satu sebabnya bisa VPN di router yang keluar lewat server yang sama. Panel hanya tahu kedua IP itu sama, bukan sebabnya. Perbandingannya memakai alamat utuh di Mac, yang tampil hanya sebagian.
- **Uji:** keluar lewat koneksi itu dan membandingkan dengan IP langsung (disamarkan). Untuk Tor juga diverifikasi lewat `check.torproject.org`. Bila hasilnya "sama", koneksi itu tidak mengubah IP yang terlihat.
- **Proxy kustom dengan login:** login disimpan di berkas izin 600 dan dipakai oleh penerus lokal (`gost`, dipasang lewat Homebrew). Login tidak masuk ke argumen proses, ke registry, ke status yang dikirim ke panel, maupun ke container Docker.
- Yang bisa dibuktikan panel hanyalah IP keluar koneksi; panel tidak bisa memeriksa isi lalu lintas aplikasi.

### Nama dan perubahan

Saat menambah, kolom **Nama** terisi dari akun yang ditempel. Bila kosong, panel memakai nama dari langganan, atau jenis dan alamat tersamar. Nama hanya untuk tampilan: id, port, dan pilihan koneksi tidak berubah saat Anda menggantinya.

**Ubah** di **Rincian** mengganti nama, atau isinya:

- **Akun atau langganan:** tempel tautan, URL langganan, atau YAML yang baru. Kolomnya selalu kosong karena yang tersimpan tidak pernah dikirim ke browser; kosongkan bila tidak diubah.
- **Proxy kustom:** skema, alamat, port, dan login. Bila alamatnya diganti, login harus diisi lagi atau dihapus, supaya login lama tidak terkirim ke alamat baru.
- **Tor:** hanya nama. WARP tidak bisa diganti namanya.

Isi baru **diuji dulu** selagi yang lama tetap berjalan. Bila tidak menjawab, tidak ada yang berubah. Proxy sistem tidak dimatikan selama proses ini, jadi aplikasi tidak keluar tanpa proxy.

### Menghapus koneksi

Semua koneksi bisa dihapus dari **Rincian**, termasuk yang dipilih.

- Selama proxy menyala lewat koneksi itu, penghapusan **ditolak**, karena aplikasi akan tiba-tiba keluar tanpa proxy. Dialognya menawarkan mematikan proxy dulu.
- Setelah koneksi yang dipilih dihapus, **tidak ada** koneksi yang dipilih. Panel tidak memilihkan yang lain.
- **VPS lewat SSH** dari versi lama tampil sebagai "Tidak didukung lagi". Koneksi itu tidak pernah dijalankan dan hanya bisa dihapus; LaunchAgent lamanya ikut dihapus. Kunci di `~/.ssh` dan akun di VPS tidak disentuh.
- Akun atau langganan: akun, kata sandi, dan URL langganannya ikut dihapus dari Mac dan tidak bisa dikembalikan.
- WARP: menghapus berarti mencopot aplikasi Cloudflare dari Mac; lihat "Pasang dan hapus WARP" di bawah.

## Akun atau langganan (Trojan, VLESS, VMess, Shadowsocks, Hysteria2)

Pilih **Tambah koneksi**, jenis **Akun atau langganan**, lalu tempel salah satu:

- **Tautan akun**, satu per baris: `trojan://`, `vless://`, `vmess://`, `ss://`, `hysteria2://` atau `hy2://`.
- **Satu URL langganan.** Jawabannya boleh YAML Clash, daftar tautan, atau daftar tautan yang di-base64.
- **YAML Clash**, berkas penuh atau hanya bagian `proxies:`.

Panel menyimpannya, menjalankannya, dan menguji servernya. Satu tempelan menjadi **satu koneksi**, berapa pun servernya. Bila paket `mihomo` belum ada, koneksinya tetap tersimpan dan **Rincian** menawarkan pemasangannya.

**Server di dalam koneksi.** Satu koneksi bisa berisi beberapa server, dan hanya satu yang dipakai pada satu waktu. Koneksi dengan satu server hanya menampilkan nama, jenis, alamat tersamar, dan jedanya. Bila ada beberapa, **Rincian** menampilkan "Server di koneksi ini":

- **Otomatis** memakai yang tercepat dan pindah sendiri bila server itu mati.
- **Pakai server ini** mengunci satu server (**Manual**). Panel tidak pindah sendiri; **Kembali ke otomatis** membatalkannya. Mengganti server hanya memutus sambungan lewat koneksi itu.
- **Uji jeda semua server** mengukur ulang. Pencarian dan saringan jenis muncul bila servernya lebih dari 10.
- Nama server bisa diganti. Pada akun yang ditempel, server juga bisa ditambah (hanya disimpan bila menjawab) atau dihapus. Daftar server langganan diatur penyedianya, jadi hanya namanya yang bisa diubah.

**Langganan.** **Perbarui langganan** mengunduh daftar terbaru; panel tidak memperbaruinya sendiri. Daftar lama tetap dipakai bila unduhan gagal atau isinya kosong. Kuota dan masa berlaku tampil bila penyedia mengirimnya.

**Sertifikat.** Sertifikat server selalu diperiksa. Bila akun meminta sebaliknya (`allowInsecure`, `skip-cert-verify`), panel berhenti dan bertanya dulu. Untuk server bersertifikat sendiri, sertakan sidik jarinya (SHA-256, 64 angka heksadesimal): `fingerprint` di YAML, atau `pcs=` di tautan Trojan/VLESS dan `pinSHA256=` di tautan Hysteria2. Dengan sidik jari, hanya sertifikat itu yang diterima.

**Yang diambil dari langganan hanya daftar servernya**, dengan isian yang dikenal. Aturan, DNS, TUN, skrip, dan pengaturan lain diabaikan. Server yang menunjuk ke Mac ini ditolak; alamat jaringan pribadi atau Tailscale hanya diterima dari akun yang Anda tempel sendiri. Langganan harus https, kecuali Anda menyetujui http. Batasnya 600 server dan 5 MB.

**Rahasia.** Akun dan URL langganan disimpan di berkas izin 600, tidak ditampilkan lagi, dan tidak masuk argumen proses, log, atau catatan aktivitas. Panel hanya menampilkan nama server, jenis, dan alamat tersamar.

**Bila gagal tersambung**, alasannya tampil di koneksi itu. Sebagian protokol tidak memberi tahu bahwa kata sandi salah: server hanya memutus sambungan, dan panel menuliskannya apa adanya. Uji yang gagal dan sudah lewat 30 detik diulang sendiri saat statusnya dibaca, jadi satu gangguan sesaat (misalnya tepat sesudah Mac dimulai ulang) tidak menempel.

Penyedia akun bisa melihat situs mana yang Anda tuju. Lewat proxy sistem hanya lalu lintas web (TCP) yang ikut; UDP ikut pada cakupan **Semua aplikasi** bila servernya membawanya.

## Cloudflare WARP

Mode, alamat proxy, sambung, putus, dan hapus WARP ada di **Rincian** baris Cloudflare WARP. IP Cloudflare dipakai bersama dan sering dikenali sebagai WARP.

### Mode WARP

WARP punya dua cara kerja. Mode **terowongan penuh** mengambil alih rute dan DNS seluruh komputer. Bila komputer juga memakai Tailscale, keduanya bertabrakan: Tailscale kehilangan UDP dan menjadi offline, sehingga akses jarak jauh lewat alamat Tailscale ikut putus. Mode **Proxy** hanya membuat terowongan untuk aplikasi yang diarahkan ke proxy SOCKS5 lokal, tanpa menyentuh rute atau DNS sistem, jadi Tailscale tetap normal.

| Mode di Rincian | Yang lewat WARP | Cara menyalakan |
| --- | --- | --- |
| Penuh | TCP dan UDP, semua aplikasi | **Buka Semua aplikasi**, lalu nyalakan di kartu Status |
| Proxy | TCP saja, aplikasi yang mengikuti proxy | **Terapkan mode** |
| Hanya DNS (DoH, DoT) | Pertanyaan DNS saja, IP tidak disembunyikan | **Terapkan mode** |

`macpanel warp mode` hanya menerima `proxy`, `doh`, dan `dot`; mode terowongan penuh (`warp`, `warp+doh`, `warp+dot`, `tunnel_only`) **ditolak** di sana. Bila mode Penuh dinyalakan langsung dari aplikasi WARP, kartu Status menulis bahwa semua aplikasi lewat WARP, sakelar **Proxy** tetap mati, dan Mode ketat tidak menjaganya. Satu-satunya yang memakai terowongan penuh adalah cakupan **Semua aplikasi**, yang mengecualikan server Tailscale lebih dulu dan mengembalikan modenya sendiri.

### Pasang dan hapus WARP

Bila WARP belum terpasang, pilih **Tambah koneksi**, jenis **Cloudflare WARP**. Panel mengunduh paket resmi Cloudflare lewat Homebrew (checksum diperiksa), memeriksa bahwa tanda tangannya dari Cloudflare, memasangnya dengan installer macOS, mendaftar, dan mengatur mode **Proxy**. WARP sengaja **belum disambungkan**: instalasi baru bawaannya terowongan penuh yang memutus Tailscale, jadi mode Proxy dipasang lebih dulu dan menyambung adalah langkah terpisah.

- Pemasangan butuh kata sandi login Mac **sekali**. Panel meneruskannya lewat stdin ke satu perintah tetap, tidak menyimpan atau mencatatnya, menyamarkannya dari keluaran, dan membatasi percobaan salah (5 kali per 10 menit, bersama dengan helper firewall).
- Memasang WARP mendaftarkan Mac ini ke Cloudflare, dan berarti Anda menerima ketentuan layanannya (`https://www.cloudflare.com/application/terms/`). Ini berlaku juga untuk `macpanel warp install`.
- macOS bisa meminta persetujuan ekstensi jaringan di Pengaturan Sistem. Itu harus Anda setujui sendiri di layar; panel tidak bisa melakukannya.
- **Hapus** (ketik ulang `warp`) memutus WARP, menghapus registrasi, lalu mencopot aplikasi lewat penghapus resmi Cloudflare. Ditolak selama proxy sistem menyala lewat WARP. Pendaftaran baru dibuat bila dipasang lagi.
- Pemasangan yang berhenti di tengah, misalnya karena pendaftarannya gagal, dilanjutkan dengan **Selesaikan pemasangan** di **Rincian** baris Cloudflare WARP, atau `macpanel warp install` di Terminal. Paketnya tidak diunduh ulang.

## Penjaga otomatis

Proxy sistem yang menunjuk ke koneksi mati akan memutus internet di aplikasi yang mengikutinya. Karena itu, saat proxy sistem menyala, sebuah LaunchAgent kecil memeriksa koneksi yang dipilih tiap beberapa detik, apa pun jenisnya. Gangguan beberapa detik diabaikan; penjaga baru bertindak bila koneksi tidak melayani **45 detik berturut-turut**: proxy sistem dimatikan dan pengaturan lama dikembalikan, jadi aplikasi keluar tanpa proxy. Bila Anda tidak mau itu terjadi, nyalakan **Mode ketat**.

Untuk akun atau langganan, "melayani" berarti server yang dipakai menjawab uji kecil lewat koneksi itu, bukan hanya port lokalnya terbuka. Dalam mode Otomatis, server lain dicoba dulu.

Penjaga tetap berjalan, dan begitu koneksi melayani stabil **30 detik** proxy sistem dinyalakan lagi otomatis (paling lama 12 jam, setelah itu nyalakan sendiri dari kartu Status). Nyala ulang otomatis dibatalkan bila Anda mematikan proxy sistem sendiri, memutus WARP saat WARP yang dipilih, atau menghapus koneksi yang dipilih.

Cakupan **Semua aplikasi** lewat WARP tidak memakai proxy sistem, karena terowongan penuh WARP tidak punya port proxy. Saat Anda pindah ke sana, proxy sistem dimatikan tanpa peringatan.

Selama proxy dimatikan penjaga, peringatan muncul di lonceng semua halaman, kecuali bila **Semua aplikasi** menyala. Selama 6 jam setelah menyala lagi, kartu Status menyebut dari jam berapa sampai jam berapa proxy itu mati. Aplikasi yang sudah terbuka selama proxy mati, terutama browser, bisa tetap memakai koneksi langsung: tutup lalu buka lagi aplikasinya. Kejadian tercatat di `~/Library/Logs/macminiops-warp-guard.log` (hanya kejadian, tidak ada baris rutin).

## Mode ketat

Bawaannya mati. Selama menyala, penjaga **tidak** mematikan proxy sistem saat koneksinya mati. Proxy sistem tetap menunjuk ke koneksi itu, jadi aplikasi yang mengikutinya kehilangan internet, bukan keluar tanpa proxy.

Saat menahan, Status menulis "Internet ditahan" dengan tiga pilihan: **Sambungkan lagi**, **Pilih koneksi lain**, atau **Matikan proxy** (aplikasi lalu keluar tanpa proxy). Peringatannya juga muncul di lonceng. Alamat lokal, jaringan rumah, Tailscale, dan `.lab` tetap langsung.

| Kejadian | Yang terjadi |
|---|---|
| Koneksi menjawab lagi | Internet kembali sendiri |
| Mac atau penjaga dimulai ulang | Proxy sistem tetap menyala; lalu lintas ditahan sampai koneksinya siap |
| Memilih koneksi lain | Koneksi baru diuji dulu, lalu proxy sistem diarahkan ke sana. Bila gagal, tetap ke koneksi lama |
| Menghentikan atau menghapus koneksi yang dipakai | Ditolak sampai proxy sistem dimatikan |
| Mematikan proxy sistem | Selalu bisa. Mode ketat tetap tersimpan untuk pemakaian berikutnya |
| Mematikan mode ketat saat menahan | Penjaga segera mematikan proxy sistem; panel bertanya dulu |

**Yang tidak dijaga** pada cakupan proxy sistem: aplikasi yang tidak mengikuti proxy sistem (alat terminal, UDP, aplikasi dengan pengaturan proxy sendiri), dan jaringan yang baru muncul sesudah proxy sistem dinyalakan, misalnya adaptor yang baru dicolok. Untuk menjaga aplikasi lain juga, pakai cakupan **Semua aplikasi**; mode ketat yang sama berlaku di sana.

## Semua aplikasi

Meneruskan sambungan TCP semua aplikasi di Mac ke koneksi yang dipilih. Secara teknis ini antarmuka TUN yang dijalankan `mihomo`.

### Menyiapkan dan menyalakan

1. Di kartu Status pilih **Semua aplikasi**, isi kata sandi login Mac, lalu tekan **Siapkan**. Kata sandi dipakai sekali lewat `sudo` dan tidak disimpan. Yang tadinya mati tetap mati. Bila disiapkan ulang selagi menyala, semua aplikasi keluar tanpa proxy sekitar setengah menit, lalu koneksi yang sama dinyalakan lagi; bila gagal, kartu Status dan lonceng peringatan mengatakannya. Kalau ingin membaca skripnya dulu, buka **Lewat Terminal saja**.
2. Nyalakan sakelar **Proxy**. Panel memeriksa koneksinya sekitar setengah menit, lalu mode ini tetap menyala sampai Anda matikan. Biarkan halamannya terbuka selama itu.
3. Bila pemeriksaannya gagal, atau panel tidak terjangkau lagi dari perangkat Anda, mode ini mati sendiri dalam 3 menit dan jaringan kembali seperti sebelumnya.

Baru setelah pemeriksaannya lulus, mode ini menyala lagi sesudah Mac dimulai ulang. Batas waktu ditegakkan layanan di Mac, jadi tetap berlaku walau panel, Tailscale, atau internet mati.

**Hentikan darurat**, di Terminal Mac: `sudo /bin/bash /Library/MacPanelTun/stop.sh`. **Hapus:** matikan proxy, buka **Batas dan cara menghentikan Semua aplikasi**, lalu tekan **Hapus dari Mac ini** (kata sandi login Mac diminta sekali). Sesudah dihentikan darurat, layanannya baru dimuat lagi bila Mac dimulai ulang atau disiapkan lagi, dan mode ini tetap mati sampai Anda menyalakannya lagi.

### Berlapis dengan VPN di router

VPN di router (misalnya OpenClash) dan Semua aplikasi adalah dua lapisan yang bisa dipakai bersama:

- **Lapisan router** mencakup perangkat di jaringan rumah, sesuai aturan router itu. Ia tidak ikut bila Mac memakai jaringan lain.
- **Lapisan Mac** mencakup aplikasi di Mac ini, di jaringan mana pun. Situs melihat IP koneksi yang dipilih.
- Tailscale dan jaringan rumah **tidak** lewat lapisan Mac. Server VPN Anda juga dihubungi langsung dari Mac, jadi lewat router seperti biasa.
- Panel **tidak bisa memeriksa** lapisan router. "IP tanpa proxy" yang diukur panel bisa saja sudah IP VPN router.

### Bila koneksinya mati

| Kejadian | Mode ketat menyala | Mode ketat mati |
|---|---|---|
| Koneksi tidak menjawab | Semua aplikasi ditahan sampai pulih | Sesudah 45 detik aplikasi keluar tanpa proxy; menyala lagi setelah pulih |
| Program TUN berhenti sendiri | Rute penahan yang sudah terpasang menolak lalu lintas; dicoba lagi sendiri | Aplikasi langsung keluar tanpa proxy; dicoba lagi, menyerah sesudah tiga kali gagal |
| Pemeriksaan saat menyalakan tidak selesai dalam 3 menit | Jaringan kembali biasa | Jaringan kembali biasa |
| Hentikan darurat atau mematikan proxy | Jaringan kembali biasa | Jaringan kembali biasa |

Selama ditahan, Tailscale, jaringan rumah, dan `.lab` dirancang tetap jalan.

**Saat lalu lintas masih bisa keluar tanpa proxy, juga dalam mode ketat:**

- beberapa detik pertama saat boot, sebelum layanannya berjalan;
- sambungan yang sudah terbuka sebelum mode ini dinyalakan, sampai ditutup;
- aplikasi yang mengikat diri ke Wi-Fi atau kabel;
- selama bagian root dipasang ulang.

Bila mode ketat mati, panel sendiri mengirim satu pertanyaan kecil ke Cloudflare (`1.1.1.1`) di luar proxy, saat akan memblokir seseorang secara otomatis atau saat Anda menekan **Periksa sekarang**. Lihat "Internet rumah Anda" di bab Akun dan keamanan.

### Batas lain

- **UDP** (panggilan video, game) ikut lewat koneksi. Panel menguji dulu apakah koneksinya benar-benar membawa UDP; bila tidak, UDP ditolak, bukan dibocorkan, dan kartu Status mengatakannya. Tor tidak membawa UDP.
- **IPv6** ke internet ditolak, dan aplikasi beralih ke IPv4. Pengecualian: Cloudflare WARP membawa IPv6 sendiri.
- **Cloudflare WARP** berpindah ke terowongan penuh selama Semua aplikasi menyala, karena proxy lokalnya hanya membawa TCP. Server Tailscale dikecualikan lebih dulu, dan bila Tailscale tetap terputus, penyalaannya dibatalkan. Koneksi antar perangkat Tailscale bisa lewat relay, jadi layar jarak jauh bisa terasa lebih lambat. Modenya kembali ke Proxy saat dimatikan. `ping` dijawab di Mac sendiri, jadi jedanya bukan jeda sebenarnya.
- **DNS** milik macOS ikut lewat koneksi, jadi operator jaringan tidak bisa membaca atau membelokkannya. Nyalakan **DNS terenkripsi** di tab DNS: DNS otomatis dari router tetap ditanyakan ke router, di luar koneksi. Selama Cloudflare WARP yang dipakai, WARP sendiri yang menangani DNS (lewat Cloudflare) dan penyedia pilihan Anda dipakai lagi sesudahnya. Bila DNS jaringan menjawab dengan alamat pengganti `198.18.x.x` (fake-IP dari router), mode ini menolak menyala dengan alasan itu.
- **Mode WARP.** Bila yang dipilih koneksi lain dan aplikasi WARP terpasang, WARP harus dalam mode Proxy. Bila tidak, mode ini menolak menyala, karena keduanya berebut rute.
- **Container Docker** keluar lewat proses di Mac, jadi seharusnya ikut. Buktikan dengan memeriksa IP dari dalam container.
- **Cek IP** tidak bisa mengukur IP tanpa proxy selama mode ini menyala.

### Yang berjalan sebagai root

Panel dan `macpanel` tidak pernah memegang root. Yang berjalan sebagai root hanya skrip di `/Library/MacPanelTun` dan salinan `mihomo` di folder yang sama, semuanya milik root dan tidak bisa ditulis akun Anda. Salinan itu diterima hanya bila sidik jari SHA-256-nya cocok dengan yang tertulis di skrip. `brew upgrade` tidak mengubahnya; bila rilis MacPanel membawa versi baru, panel meminta penyiapan ulang.

Akun Anda hanya bisa mengirim permintaan pendek (coba, pertahankan, ganti, matikan) berisi nomor port dan alamat IP server VPN. Akun, kata sandi, dan nama server tidak dikirim. Program lain yang berjalan di akun Anda juga bisa mengirim permintaan itu, jadi mode ini melindungi dari salah jalur, bukan dari malware di Mac.

## WebRTC di browser

Panggilan video di browser (WebRTC) bisa memakai UDP langsung, di luar proxy sistem, sehingga situs bisa membaca IP Anda tanpa proxy. Cakupan **Semua aplikasi** menutup jalur ini untuk semua browser. Bagian **WebRTC** di kartu Perlindungan hanya menampilkan browser yang terpasang. Menutupnya bisa membuat panggilan video gagal atau lebih lambat.

| Browser | Yang bisa dilakukan |
|---|---|
| Firefox | Sakelar di panel. Mematikan WebRTC sepenuhnya lewat kebijakan Firefox di akun Anda, tanpa hak administrator. Nilai sebelumnya disimpan dan dikembalikan saat dimatikan. Berlaku setelah Firefox dibuka ulang. |
| Chrome, Edge | Atur sendiri: pasang ekstensi Google **WebRTC Network Limiter**, lalu pilih **Use my proxy server (if present)** di tiap profil. |
| Brave | Atur sendiri: `brave://settings/privacy`, **WebRTC IP handling policy**, **Disable non-proxied UDP**. |
| Safari | Tidak ada pengaturan resmi yang ditemukan. Pakai browser lain untuk situs yang tidak boleh mengetahui IP Anda tanpa proxy. |

Panel tidak membuat sakelar untuk Chrome, Edge, dan Brave. Aturan yang wajib diikuti browser itu hanya bisa dipasang lewat profil perangkat dengan hak administrator, dan panel tidak memegangnya.

Ini hanya menutup satu jalur. Situs masih bisa mengenali Anda dari akun yang masuk, cookie, zona waktu, dan ciri browser.

## DNS terenkripsi

Menyembunyikan IP belum cukup bila DNS masih bocor. DNS biasa (port 53) tidak terenkripsi, dan sebagian operator jaringan **mencegatnya lalu mengalihkannya ke resolver mereka sendiri**, bahkan saat komputer bertanya ke `1.1.1.1`. Akibatnya situs pemeriksa bisa menampilkan resolver ISP, walau IP web sudah berubah. Mode `proxy` WARP, misalnya, menyelesaikan nama situs lewat resolver sistem, jadi nama itu ikut dicegat.

Kartu **DNS terenkripsi** di **Sistem > DNS** memasang rantai lokal: resolver macOS, lalu dnsmasq, lalu `dnscrypt-proxy` yang berbicara DNS-over-HTTPS ke penyedia pilihan (Cloudflare, Quad9, atau Google). DoH tidak bisa dibelokkan seperti DNS biasa.

- **Menyalakan:** tekan **Nyalakan DNS terenkripsi**, pilih penyedia, lalu ketik kata sandi login Mac. Kata sandi dipakai sekali untuk satu langkah `sudo` (memulai ulang dnsmasq) dan tidak disimpan. Panel memasang `dnscrypt-proxy` lewat Homebrew bila belum ada.
- **Aman dari salah pasang:** DNS sistem baru diganti setelah rantai terbukti menjawab dan nama `*.lab` tetap terjawab. Bila ada tahap yang gagal, semua diurungkan dan DNS sistem tidak disentuh.
- **Penjaga dan cadangan:** dnsmasq mencoba DoH lebih dulu dan hanya jatuh ke DNS biasa penyedia yang sama bila DoH tidak menjawab (mis. setelah Mac dimulai ulang, sebelum login, saat agen DoH belum berjalan), supaya internet dan Tailscale tidak putus. Bila seluruh rantai mati sekitar satu menit padahal internet hidup, DNS semula dipakai **sementara** dan kartu menampilkan "Menyala, tertahan"; begitu rantai pulih, DNS kembali terenkripsi sendiri. Selama **Semua aplikasi** menyala, yang dipakai sementara adalah DNS biasa penyedia yang sama lewat koneksi, bukan DNS router. Jaringan yang belum siap (Mac baru menyala, internet putus) tidak mengubah apa pun. Selama jalur cadangan atau DNS semula dipakai, DNS tidak terenkripsi.
- **Mematikan:** satu tombol, tanpa kata sandi. DNS tiap layanan jaringan dikembalikan persis seperti semula (termasuk "otomatis").
- **Uji pencegatan:** membandingkan resolver yang terlihat situs luar lewat DNS biasa dan lewat DoH. "Dicegat" berarti resolvernya berbeda dan tidak memperkenalkan diri sebagai penyedia yang dituju. Bila salah satu jalur tidak menjawab, hasilnya "belum bisa disimpulkan", bukan tebakan. Selama **Semua aplikasi** menyala tidak ada yang perlu diuji, karena DNS biasa pun dijawab lewat koneksi.

Batas yang perlu diketahui: operator tetap bisa melihat bahwa Anda memakai DNS terenkripsi, hanya namanya yang tidak terbaca; penyedia DoH yang Anda pilih bisa melihat nama yang dicari; dan dnsmasq juga meneruskan nama non-`.lab` ke DoH bagi perangkat yang memakainya sebagai DNS lewat Tailscale. Situs uji bisa menampilkan resolver lama beberapa saat karena cache.

## Aplikasi Docker (lewat Terminal)

Container Docker tidak mengikuti proxy sistem. Tab Proxy tidak punya kartu untuk ini; bila sebuah aplikasi masih diarahkan ke proxy dari panel, tab menampilkan pemberitahuan dengan tombol untuk mematikannya. Selebihnya lewat `macpanel warp app status | on | off`, yang memakai koneksi yang dipilih.

- **Aplikasi katalog yang mendukung proxy** (saat ini ScopeWeaver): `macpanel` menulis alamat `socks5://host.docker.internal:<port>` ke pengaturan aplikasi lalu memulai ulang container-nya. Proxy yang Anda pasang sendiri disimpan dan dikembalikan persis saat dimatikan.
- **Proyek Docker Compose lain:** berkas compose Anda **tidak diubah**. `macpanel` membuat berkas tambahan di `~/.config/macminiops/warp-compose/<proyek>.yaml` berisi variabel proxy dan membuat ulang service yang berjalan. Data di volume aman; data yang hanya ada di dalam container hilang. Mematikan menghapus berkas itu dan membuat ulang service dengan berkas asli. Proyek di luar folder rumah Anda, atau berupa symlink, ditolak.
- Menyalakan hanya bisa bila koneksi yang dipilih melayani dan **terjangkau dari dalam container**; `macpanel` mengujinya dulu.
- Setelah berganti koneksi, aplikasi yang sudah menyala masih memakai koneksi lama; matikan lalu nyalakan lagi.
- Yang terbukti hanya pengaturannya terpasang dan proxy terjangkau. Sebagian aplikasi mengabaikan variabel proxy.

## Dari terminal

```
macpanel warp sysproxy on | off | status     # proxy sistem lewat koneksi yang dipilih
macpanel warp strict on | off | status       # mode ketat
macpanel tun status                          # cakupan Semua aplikasi
macpanel tun setup | remove                  # siapkan atau hapus (kata sandi login Mac)
macpanel tun script install | remove         # cetak skripnya saja, untuk dibaca lalu dijalankan dengan sudo
macpanel tun trial                           # nyalakan 3 menit; mati sendiri bila tidak dipertahankan
macpanel tun keep | off                      # pertahankan, atau matikan
macpanel webrtc status                       # browser terpasang dan yang bisa diatur
macpanel webrtc on | off firefox
macpanel warp ip                             # IP tanpa proxy vs lewat koneksi yang dipilih (disamarkan)
macpanel egress status                       # semua koneksi; active: null = tidak ada yang dipilih
macpanel egress add tor | custom ...         # daftarkan koneksi (belum dijalankan)
macpanel egress add proxy --name <nama> < akun.yaml                 # akun, URL langganan, atau YAML Clash dari stdin
    [--tls ask|verify|insecure] [--allow-http]               # bawaan ask: berhenti bila akun minta sertifikat tidak diperiksa
macpanel egress start | stop | remove | use | test <koneksi>
macpanel egress servers | delay | refresh <koneksi>               # daftar server, uji jeda semua, perbarui langganan
macpanel egress edit <koneksi> --name=<nama>                      # ganti nama tampil
macpanel egress edit <koneksi> --config-stdin < akun.yaml         # ganti isi: diuji dulu, yang lama tetap bila gagal
macpanel egress server add <koneksi> < akun.txt                   # tambah server ke akun yang ditempel
macpanel egress server rename <koneksi> <server> <nama>
macpanel egress server remove <koneksi> <server>
macpanel egress pick <koneksi> <kunci|nama server|auto>
macpanel egress install-tool tor | custom | proxy   # pasang tor, gost, atau mihomo lewat Homebrew
macpanel warp status                         # status gabungan (JSON)
macpanel warp connect | disconnect
macpanel warp mode proxy                     # proxy | doh | dot; mode terowongan penuh ditolak
macpanel warp install | uninstall [--password-stdin] [--dry-run]
macpanel warp app status                     # aplikasi Docker yang mendukung proxy
macpanel warp app on | off <aplikasi|proyek-compose>
macpanel doh status | on | off | test
```
