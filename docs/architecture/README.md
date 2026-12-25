# Arsitektur kode

Dokumen ini adalah peta untuk siapa pun yang mau menambah atau mengubah fitur. Keputusan di balik struktur ini ada di [ADR 0001](../adr/0001-struktur-repo.md).

## Lapisan dan aturan ketergantungan

```
cmd/panel            titik masuk: serve, user, token, settings, init-key        (lapisan 6)
cmd/genapi           generator OpenAPI, tipe path UI, kamus galat, pesan ponsel (lapisan 6)
cmd/fwhelper         helper root firewall, proses terpisah dari panel            (lapisan 6)
internal/testenv     utilitas tes (aplikasi uji + fake `lab`)                   (lapisan 6)
internal/server      akar komposisi: tabel rute, NewApp, Handler                (lapisan 5)
internal/overview    agregator: peringatan dari beberapa domain                 (lapisan 4)
internal/<domain>    handler dan logika satu domain                              (lapisan 3)
internal/core        App, middleware, sesi, runner `lab`, validator bersama      (lapisan 2)
internal/store       SATU-SATUNYA tempat SQL (SQLite): skema, migrasi, query    (lapisan 1)
internal/crypto      hash kata sandi, TOTP, enkripsi, token acak                (lapisan 0)
internal/qr          kode QR untuk kunci 2FA                                    (lapisan 0)
internal/version     nomor versi yang ditanam saat membangun                    (lapisan 0)
```

Aturan 1 sampai 3 dijaga otomatis oleh `internal/archtest` (gagal di `make check` bila dilanggar); aturan 4 dijaga saat review:

1. Lapisan bawah tidak mengimpor lapisan atas.
2. **Paket domain tidak saling mengimpor.** Kode yang dipakai dua domain dipindah ke `core`.
3. SQL (`database/sql`, driver SQLite) hanya di `internal/store`.
4. Semua perintah ke mesin lewat `core.App.RunLab` / `RunLabTimeout` / `Mutate` (argumen berupa list, tanpa shell). Tidak ada `exec.Command` di domain, kecuali pengumpul metrik (`internal/system/metrics.go`) yang hanya membaca. Langkah `sudo` lewat `core.App.RunSudo`.

## Paket

| Paket | Isi |
|---|---|
| `core` | `App` (kontainer ketergantungan), `Route` + `Level` (Public/Pwd/Full/Any), middleware `Wrap` (sesi, CSRF, token API, step-up, viewer), `RunLab`, `Record` (audit + job), `StartAsync` (aksi latar belakang), validator bersama (nama situs, port terlarang, versi PHP), `Local[T]` (state milik domain) |
| `store` | `Store` dan semua query: pengguna, sesi, percobaan login, audit berantai, job, token API, perangkat tepercaya, 2FA, pengaturan, webhook, versi konfigurasi nginx, metrik, retensi |
| `crypto` | Argon2id, TOTP, recovery code, `Seal`/`Open` (AES-GCM) |
| `qr` | satu-satunya pembuat kode QR: baris matriks untuk UI, setengah blok untuk Terminal |
| `version` | versi, commit, dan waktu bangun; diisi `scripts/version.sh` lewat `-ldflags` |
| `auth` | login, TOTP, logout, step-up, `/me`, profil, bahasa, sesi, riwayat dan peringatan login, perangkat tepercaya, 2FA, token API |
| `accounts` | manajemen akun panel (admin) |
| `settings` | nama panel dan tema |
| `setup` | keadaan pemasangan (kartu "Mulai di sini", halaman Kesehatan pemasangan), rencana sebelum memasang, pasang Redis dan mise (mesin database: `databases/install.go`) |
| `sites` | situs nginx: daftar, tambah/hapus, konfigurasi dan templat, parser kebijakan nginx, basic-auth dan IP, domain tambahan, `.env`, log dan trafik, akses publik sementara, pasang cepat dan kloning |
| `domain` | akhiran domain lokal: periksa, ganti, selesaikan, batalkan |
| `deploy` | langkah deploy per situs, kunci deploy, penyiapan Laravel, dan penerima webhook GitHub (listener terpisah) |
| `databases` | MariaDB/MySQL/PostgreSQL: buat, hapus, dump, restore, unggah, konfigurasi, user dan hak, kata sandi root, pindah versi mesin |
| `redis` | penelusur kunci Redis |
| `backup` | jadwal dan lokasi backup, daftar, ekstrak, pembersihan, pulihkan dari backup |
| `phpruntime` | versi PHP dan default CLI, ekstensi, ini pool FPM, Composer, runtime mise |
| `updates` | rencana dan pembaruan paket, pembaruan otomatis, inventaris dan penghapusan paket Homebrew |
| `tasks` | worker (launchd) dan cron job |
| `jobs` | status job latar belakang |
| `services` | layanan dan aplikasi (daftar, mulai/hentikan, pasang/hapus) |
| `docker` | container, image, proyek Compose, katalog aplikasi, lokasi data, nyala dan mati |
| `system` | pengumpul metrik, proses, disk internal dan eksternal, memori, keamanan, DNS, Tailscale, retensi riwayat, `healthz` |
| `hardware` | suhu, kipas, daya, tekanan memori, SMART, perkiraan disk penuh, ambang peringatan |
| `netmon` | pemantauan Tailscale, internet, dan DNS |
| `diskclean` | pembersihan disk (`lab clean`) |
| `exposure` | layanan yang terbuka ke jaringan rumah |
| `firewall` | blokir port; berbicara dengan helper root lewat `lab firewall` |
| `fwhelper` | inti helper root firewall, dipakai `cmd/fwhelper` |
| `warp` | tab Proxy dan DNS terenkripsi: koneksi, WARP, mode ketat, Semua aplikasi, WebRTC, DoH |
| `panelaccess` | daftar perangkat yang boleh membuka panel |
| `overview` | peringatan dan notifikasi ponsel (ntfy) |
| `docs` | dokumentasi di dalam panel |
| `web` | berkas statis UI |
| `apispec`, `archtest`, `testenv` | generator spesifikasi API, tes aturan lapisan, utilitas tes |

## Pola yang dipakai

- **Handler**: `func Nama(a *core.App, w http.ResponseWriter, r *http.Request, ss *store.Session)`. Didaftarkan satu kali di `internal/server/server.go` (tabel `Routes`, satu-satunya daftar rute). Tes `TestEveryRoute` memastikan semua rute selain `Public` menolak permintaan tanpa sesi.
- **Aksi mutasi**: `a.Mutate(args, stdin)` lalu `a.Record(...)` (audit). Aksi lama: `a.StartAsync(...)` (job, hasil dipantau UI).
- **State milik domain**: jangan menambah field ke `core.App`. Pakai `core.Local[T](a, "kunci")` dengan struct privat di paket domain.
- **Respons**: `core.WriteJSON`, `core.WriteError`. Input: `core.DecodeJSON` (batas ukuran, field asing ditolak).
- **Nama**: handler diekspor tanpa awalan `h` (`auth.Login`). Struct JSON memakai tag, sehingga bentuk API tidak berubah saat nama Go berubah.

## Menambah fitur baru

1. Tentukan domainnya. Kalau belum ada, buat `internal/<domain>/` (lapisan 3; jangan mengimpor domain lain).
2. Tulis handler di paket itu; validasi input di sana; kerjakan lewat `core`.
3. Daftarkan rute di `internal/server/server.go` dengan `Level` yang tepat (aksi destruktif: `core.Full` + `RequireStepUp` + ketik ulang nama).
4. Tabel atau kolom baru: tambahkan di `internal/store` (skema + migrasi, tanpa mengabaikan galat).
5. Tes HTTP di `internal/server/<domain>_test.go` memakai `testenv` (fake `lab`); tes fungsi murni di paket domain itu sendiri.
6. Perintah baru di CLI: lihat aturan CLI di bawah. UI: halaman di `ui/src/features/<domain>`.
7. `make check` harus lulus. Perbarui CHANGELOG.

## Pagination dan retensi

Daftar yang tersimpan di database (audit, jobs) dipaginasi di server dengan cursor:

```
GET /api/audit?limit=25&cursor=<next>&q=<teks>
-> {"rows": [...], "next": <id atau 0>, "total": <jumlah yang cocok q>}
```

- `limit` 1-200 (bawaan 25); di luar itu ditolak 400, bukan diam-diam diganti. `cursor` adalah `next` dari halaman sebelumnya; 0 berarti tidak ada halaman lagi.
- Cursor (bukan offset) dipakai karena baris baru terus masuk di depan; offset akan menggeser isi halaman saat dibaca.
- `q` mencari tanpa membedakan huruf besar/kecil; `%`, `_`, `\` dan tanda kutip diperlakukan sebagai huruf biasa.
- Implementasi generik: `store.paged` dan `core.PageParams`. Daftar baru memakai keduanya, tidak menulis ulang.
- `/api/jobs` tetap menyertakan kunci lama `jobs` di samping `rows`.
- Retensi (`internal/system/retention.go`): audit 365 hari (sisa minimal 1000 baris), jobs 90 hari (sisa minimal 200, job berjalan tidak disentuh). Pemangkasan audit menyimpan hash baris terakhir yang dibuang sebagai jangkar (`audit_anchor`) dalam transaksi yang sama; `VerifyAudit` mulai dari jangkar itu, jadi rantai tetap dapat diverifikasi.
- Jebakan: koneksi SQLite hanya satu (`SetMaxOpenConns(1)`). Jangan memanggil `Setting()` atau query lain saat `rows` masih terbuka; itu deadlock.

## API dan UI

- **Satu sumber kebenaran untuk rute.** `internal/server.Routes()` adalah tabel rute. `cmd/genapi` (paket `internal/apispec`) menurunkan `docs/openapi.json` (OpenAPI 3.1) dan `ui/src/api.gen.ts` dari tabel itu, serta `err.id.ts` dari `internal/core/errtexts.go`. Arah sebaliknya: kalimat pesan ke ponsel (`internal/overview/notify_text_gen.go`) diturunkan dari kamus UI (`alert.*`, `push.*`), jadi mengubah kalimat peringatan di kamus juga butuh `make gen-api`. Jalankan `make gen-api` setelah mengubah rute atau pesan galat; `make check` menjalankan `api-check` dan gagal bila berkas di disk tidak sinkron.
- **Cakupan yang jujur.** Yang dihasilkan: path, metode, parameter path dan query, isian JSON, tingkat akses (`x-level`), dan apakah token API boleh memanggil (`x-token`). Isian dan query dibaca `cmd/genapi/inputs.go` dari struct di handler, jadi tidak ada daftar kedua; isian mana yang wajib tidak ditandai. Skema respons TIDAK dihasilkan: handler menulis map dinamis. Tipe respons tetap ditulis di sisi UI (`get<T>`).
- **Path diperiksa saat kompilasi.** `get()` dan `post()` di `ui/src/api.ts` hanya menerima `GetUrl`/`PostUrl`. Path yang salah ketik atau rute yang sudah dihapus di server membuat `tsc` gagal. Path yang dirakit dari variabel harus dideklarasikan `as const` agar tetap bertipe templat literal.
- **Struktur UI.** `ui/src/features/<domain>/` memuat logika murni (`model.ts`, diuji unit), komponen, dan hook per domain. `pages/*.tsx` merakitnya menjadi halaman; sebagian halaman lama masih memuat komponennya sendiri. Kerangka dan menu ada di `App.tsx`, alamat halaman di `route.ts`, gaya di `skins.ts` dan `skins.css`, teks di `i18n/locales/`.
- **Daftar.** `features/list/paging.ts` (murni): saring, potong halaman, gabung halaman cursor. `ListTools.tsx`: `useListView`, `ListSearch`, `Pager`, `PagedList` untuk data yang sudah dimuat penuh. `useCursorList.ts`: halaman cursor dari server dengan pencarian server dan penjaga respons basi. Aturan yang bergantung pada posisi baris (mis. "backup terbaru tidak boleh dihapus") harus memakai identitas (`newestName`), bukan indeks, karena posisi berubah saat difilter atau dipaginasi.
- **Log.** `features/logs/LogView.tsx` adalah satu-satunya penampil log (saring, jumlah baris, ikuti, salin, unduh; isinya selalu teks). Log baru memakainya dengan memberi fungsi `load(n)`; `usage.test.tsx` menolak penampil kedua. Log yang berkasnya ada di folder proyek dibaca lewat `internal/sites/logs.go`: nama berkas dari daftar tetap, dibuka lewat `os.Root`, paling banyak 1 MB dari ujungnya.
- **Tes UI.** `vitest` dengan `jsdom` dan Testing Library untuk komponen interaktif (`*.test.tsx` memakai `// @vitest-environment jsdom`); logika murni tetap di lingkungan node.

## CLI `lab` (Python)

```
cli/lab              entri tipis (menaruh cli/ di sys.path lalu memanggil labcli.cli.main)
cli/labcli/
  core.py            fondasi: jalur, lingkungan, die/sh/stream/lab, validator situs (tidak mengimpor domain)
  cli.py             SATU-SATUNYA tabel perintah: build_parser() dan HANDLERS
  db*.py             database, user dan hak, pengaturan server, pindah versi mesin
  site.py nginx.py apache.py public.py domain.py          situs, akses publik, akhiran domain
  siteroots.py sitesrc.py detect.py                       folder dan PHP tiap situs, sumber situs (folder, Git), pengenalan jenis proyek
  php*.py ext.py ini.py composer.py runtime.py            PHP dan runtime
  deploy.py install.py projects.py laravel.py             deploy, pasang cepat, proyek aplikasi
  gitrepo.py laravelsetup.py                              git dengan kunci deploy dan sidik jari server, penyiapan awal Laravel
  worker.py cronspec.py launchd.py autosched.py           tugas dan jadwal di launchd
  backup*.py restore*.py setup.py preflight.py uninstall*.py   backup, pemulihan, pasang ulang, pemeriksaan sebelum memasang, copot
  update*.py autoupdate.py pkg*.py                        pembaruan dan paket Homebrew
  clean*.py memswap.py volumes.py volscan.py drives.py    disk dan memori
  docker*.py catalogsrc.py dockerapps/                    Docker dan katalog aplikasi
  warp.py warpfull.py mihomo.py proxy*.py appproxy.py tun.py webrtc.py securedns.py   proxy dan DNS terenkripsi
  subfetch.py clashyaml.py   unduh dan baca langganan proxy dari sumber yang tidak dipercaya
  regproxy.py        proxy registry npm lokal (`lab proxy`)
  undo.py shared_en.py   pembatalan pekerjaan setengah jadi; galat bersama dalam bahasa Inggris
  tunroot/           skrip root mode Semua aplikasi (disalin ke /Library/MacPanelTun)
  dnslock.py dnsroot/   dnsmasq dari berkas milik root (`lab dns`) dan skrip root-nya (disalin ke /Library/MacPanelDNS)
  firewall.py exposure.py netcheck.py dnscheck.py tailscale.py hardware.py sysinfo.py services.py redis.py
cli/tests/           pytest: golden bantuan, matriks layanan dan database, dokumen, smoke tiap perintah; tes live (MACPANEL_LIVE=1)
cli/panelctl         klien API panel untuk skrip dan agen AI
cli/*.sh             skrip yang dipanggil launchd (backup, logrotate, penjaga PostgreSQL) dan addsite
```

Aturan CLI:
1. `core` tidak mengimpor domain, dan tidak ada siklus impor di tingkat modul. Modul boleh memakai modul lain sekelompoknya (mis. `dbcore`, `phpenv`); yang dipakai dua kelompok dipindah ke modul di bawah keduanya. Delapan siklus lama tersembunyi di impor dalam fungsi: `cli/tests/test_import_graph.py` mencatatnya dan menolak yang baru.
2. Perintah dijalankan dengan list argumen lewat `core.sh` / `core.stream` (tanpa shell). Rahasia hanya lewat stdin atau berkas 0600, tidak pernah argumen.
3. Bentuk perintah adalah kontrak dengan panel (Go) dan agen AI. `cli/tests/test_help_golden.py` membandingkan seluruh pohon bantuan dengan snapshot; ubah snapshot (`python3 cli/tests/update_golden.py`) hanya untuk perubahan yang disengaja.
4. Perintah baru: fungsi di modul domain, parser di fungsi `reg_*` pada `cli.py`, entri di `HANDLERS`, tes, lalu dokumentasi.

## Nama internal yang sengaja tetap

`macminiops` adalah nama internal, bukan nama produk. Ia dipakai untuk label launchd `com.macminiops.*` (tugas buatan pengguna memakai `com.lab.worker.*` dan `com.lab.job.*`), folder `~/.config/macminiops`, `/etc/pf.macminiops.conf`, `/usr/local/libexec/macminiops-*`, dan log `macminiops-*.log`. Menggantinya berarti memigrasi agen, helper root, dan isi backup di setiap pemasangan, tanpa manfaat bagi pengguna. Agen dan berkas baru memakai awalan yang sama; jangan menambah nama lain.
