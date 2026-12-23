# Audit tata letak

Memeriksa setiap halaman panel di beberapa lebar layar dan melaporkan:

- `TUMPUK`: dua elemen bersaudara saling menimpa.
- `LUBER`: isi keluar dari kotaknya (kecuali area yang memang bisa digeser, seperti `.tbl-wrap`).
- `TERLIPAT`: tombol, chip, label, atau judul kolom yang terlipat jadi beberapa baris.
- `HALAMAN-LEBAR`: halaman melebar ke samping (dibandingkan dengan lebar layar, bukan `innerWidth`: di HP viewport ikut melebar bila isinya terlalu lebar).
- `KELUAR-LAYAR`: elemen di bilah atas atau halaman yang keluar dari layar (mis. avatar terpotong), di luar area yang bisa digeser.
- `INSET`: baris tabel bertumpuk (`.tbl-stack` di HP) yang isinya tidak sejajar dengan padding isi kartu.
- `LABEL-MONO`: label `data-label` yang ikut huruf mono dari selnya.
- Khusus layar sentuh (`hover: none`): `HOVER-SENTUH` (aturan `:hover` aktif tanpa `@media (hover: hover)`, lengket setelah diketuk di iOS), `TARGET-KECIL` (kontrol < 44 px), `INPUT-ZOOM` (kolom isian < 16 px, Safari memperbesar halaman saat fokus).

Jalankan sebelum dan sesudah mengubah CSS, lalu bandingkan hasilnya.

## Cara pakai

1. Siapkan instance uji (port 9102, folder `/tmp/p-test` berisi `pw` dan `setup.txt` dari `panel user add`), dengan UI hasil `npx vite build --outDir /tmp/ui-test`.
2. Di sesi browser-harness:

   ```python
   exec(open(os.path.expanduser("~/MacPanel/server/panel/ui/scripts/layout-audit/audit_run.py")).read())
   for w, h in [(2560, 1300), (1920, 1080), (1440, 900), (1280, 800), (1024, 768), (390, 844)]:
       print(w, audit_width(w, h, "/tmp/audit.json", user="uitest"))
   # HP: lebar < 760 diemulasikan sebagai layar sentuh (pointer coarse, tanpa hover) seperti iPhone Safari
   for w, h in [(320, 700), (375, 812), (390, 844), (430, 932)]:
       for th in ("light", "dark"):
           print(w, th, audit_width(w, h, "/tmp/audit.json", user="uitest", theme=th))
   print(summarize("/tmp/audit.json"))
   ```

   `PAGES` memuat semua rute termasuk sub-tab (`sistem/terpasang`, `tugas/job`, ...). Bila tab browser lain (about:blank) aktif, emulasi lebar tidak berlaku: tutup tab itu dulu.

   Jalankan per dua atau tiga lebar per panggilan: koneksi CDP kadang putus, dan hasil yang sudah ada di JSON dilewati saat diulang.

Login otomatis memakai gaya `kertas`. Untuk memeriksa gaya lain, ganti nilai `panel-skin` di `ensure_login`.

## Temuan yang wajar

- `TERLIPAT th` di Aplikasi, Docker, Worker dan cron, Sistem > Paket, dan judul kartu tabel bertumpuk di HP: sel nama berisi nama dan keterangan dalam beberapa baris.
- `LUBER span.row`/`button.switch` di Proxy: area sentuh `::before` saklar sengaja lebih besar.
- `LUBER div.stack` yang memuat `.tbl-wrap`: tabel sengaja melebar ke tepi kartu.
- Jalur atau teks panjang di HP yang terlipat beberapa baris.

Variabel lingkungan: `LAYOUT_AUDIT_BASE` (bawaan `http://127.0.0.1:9102/`), `LAYOUT_AUDIT_TEST_DIR` (bawaan `/tmp/p-test`), `LAYOUT_AUDIT_DIR` (folder skrip ini; isi bila repo tidak di `~/MacPanel/server/panel`).
