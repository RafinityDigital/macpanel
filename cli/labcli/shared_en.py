"""Failure reasons from the shared modules in English, for commands that accept --lang en (`macpanel setup`, `macpanel restore`).

dbswitch, dbcore, db, and domain are also used by commands without --lang, so their errors are written in Indonesian (in the panel the UI dictionary translates
them, with the same sentences). Key = the Indonesian text, {x} = the part that changes.
"""

from labcli.uninstall_en import translator

EN = {
    "{a} gagal (kode {b}): {c}": "{a} failed (code {b}): {c}",
    "server tujuan tidak siap dalam 120 detik": "the target server was not ready within 120 seconds",
    "server tujuan berhenti saat dinyalakan: {a}": "the target server stopped while starting: {a}",
    "nama database tidak biasa; migrasi otomatis ditolak": "unusual database name; automatic migration refused",
    "kata sandi root {a} tidak ada di db.env": "the {a} root password is not in db.env",
    "db.env tidak terbaca": "db.env could not be read",
    "format versi tidak valid": "invalid version format",
    "brew install {a} gagal; tidak ada yang diubah": "brew install {a} failed; nothing was changed",
    "kredensial root database belum ada ({a}); pasang mesinnya di halaman Database, atau jalankan macpanel setup db mariadb|mysql|pgsql": "the database root credentials are missing ({a}); install an engine on the Databases page, or run macpanel setup db mariadb|mysql|pgsql",
    "kata sandi root PostgreSQL tidak ada di db.env": "the PostgreSQL root password is not in db.env",
    "baris {a} memuat perintah klien MySQL yang tidak diizinkan (shell/berkas)": "line {a} contains a MySQL client command that is not allowed (shell or file)",
    "baris {a} memuat meta-perintah psql yang tidak diizinkan (mis. shell atau copy berkas)": "line {a} contains a psql meta-command that is not allowed (e.g. shell or file copy)",
    "mkcert gagal: {a}": "mkcert failed: {a}",
    "melewati batas waktu total {a} menit sebelum {b}": "the total limit of {a} minutes was reached before {b}",
    "{a} tidak selesai dalam {b} menit": "{a} did not finish within {b} min",
    "brew install {a} gagal; tidak ada yang diubah. Pesan brew: {b}": "brew install {a} failed; nothing was changed. Message from brew: {b}",
    "versi psql ini terlalu lama untuk memuat dump dengan aman. Perbarui PostgreSQL, lalu ulangi": "this psql version is too old to load a dump safely. Update PostgreSQL, then try again",
    "{a} sudah terpasang": "{a} is already installed",
    "memasang {a} (percobaan {b}/{c})...": "installing {a} (attempt {b}/{c})...",
    "cluster kosong bawaan post_install dibuang": "the empty cluster that post_install created was removed",
}
translate = translator(EN)
