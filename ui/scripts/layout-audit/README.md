# Audit tata letak

Memeriksa setiap halaman panel di beberapa lebar layar dan melaporkan:

- `TUMPUK`: dua elemen bersaudara saling menimpa.
- `LUBER`: isi keluar dari kotaknya (kecuali area yang memang bisa digeser, seperti `.tbl-wrap`).
- `TERLIPAT`: tombol, chip, label, atau judul kolom yang terlipat jadi beberapa baris.
- `HALAMAN-LEBAR`: halaman melebar ke samping.

Jalankan sebelum dan sesudah mengubah CSS, lalu bandingkan hasilnya.

## Cara pakai

1. Siapkan instance uji (port 9102, folder `/tmp/p-test` berisi `pw` dan `setup.txt` dari `panel user add`), dengan UI hasil `npx vite build --outDir /tmp/ui-test`.
2. Di sesi browser-harness:

   ```python
   exec(open(os.path.expanduser("~/MacPanel/server/panel/ui/scripts/layout-audit/audit_run.py")).read())
   for w, h in [(2560, 1300), (1920, 1080), (1440, 900), (1280, 800), (1024, 768), (390, 844)]:
       print(w, audit_width(w, h, "/tmp/audit.json", user="uitest"))
   ```

   Jalankan per dua atau tiga lebar per panggilan: koneksi CDP kadang putus, dan hasil yang sudah ada di JSON dilewati saat diulang.

## Temuan yang wajar

- `TERLIPAT th` di Aplikasi, Docker, dan Worker dan cron: sel nama berisi nama dan keterangan dalam dua baris.
- `LUBER div.stack` yang memuat `.tbl-wrap`: tabel sengaja melebar ke tepi kartu.
- Jalur atau teks panjang di HP yang terlipat beberapa baris.

Variabel lingkungan: `LAYOUT_AUDIT_BASE`, `LAYOUT_AUDIT_TEST_DIR`, `LAYOUT_AUDIT_DIR`.
