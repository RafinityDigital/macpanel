"""English text for `macpanel uninstall --lang en`. Key = the Indonesian text in uninstall.py, {x} = the part that varies.

The user reads the plan in Terminal right before deleting something, so it has to be in the language they use in the panel. A test prints the full plan of all
three levels and fails when a text is missing here.
"""

import re

EN = {
    # fase
    "L1 persiapan": "L1 preparation",
    "L1 panel": "L1 panel",
    "L1 firewall": "L1 firewall",
    "L2 worker": "L2 workers",
    "L2 situs": "L2 sites",
    "L2 aplikasi": "L2 apps",
    "L2 firewall": "L2 firewall",
    "L3 backup": "L3 backup",
    "L3 hapus": "L3 delete",
    "L3 akhir": "L3 final",
    "L4 tailscale": "L4 tailscale",
    # step markers
    "[hapus] ": "[delete] ",
    "[simpan] ": "[save] ",
    "[Anda jalankan] ": "[you run] ",
    "[periksa] ": "[check] ",
    "[sudo] ": "[sudo] ",
    "[backup] ": "[backup] ",
    # steps
    "lepas mode semua aplikasi (TUN) lebih dulu, di Terminal: {cmd}": "remove all-apps mode (TUN) first, in Terminal: {cmd}",
    "pastikan tidak ada perubahan firewall yang masih menunggu konfirmasi": "make sure no firewall change is still waiting to be confirmed",
    "kembalikan WARP dari terowongan penuh ke mode Proxy": "return WARP from its full tunnel to Proxy mode",
    "kembalikan proxy sistem macOS ke pengaturan sebelum MacPanel": "restore the macOS system proxy to its settings before MacPanel",
    "kembalikan DNS sistem ke pengaturan sebelum MacPanel": "restore the system DNS to its settings before MacPanel",
    "pastikan proxy dan DNS sistem tidak lagi menunjuk ke layanan yang akan dilepas": "make sure the system proxy and DNS no longer point to services about to be removed",
    "kembalikan pengaturan WebRTC Firefox": "restore the Firefox WebRTC setting",
    "tutup alamat publik sementara situs {n}": "close the temporary public address of site {n}",
    "tutup alamat tetap di domain {d}, lalu hapus catatan DNS, tunnel, dan kredensialnya": "close the fixed addresses under {d}, then delete their DNS records, the tunnel, and its credentials",
    "hentikan LaunchAgent {a}": "stop LaunchAgent {a}",
    "hapus {f}": "delete {f}",
    "hapus terusan DNS terenkripsi dari dnsmasq": "delete the encrypted DNS forwarding from dnsmasq",
    "mulai ulang dnsmasq tanpa terusan itu": "restart dnsmasq without that forwarding",
    "hentikan helper root firewall": "stop the root firewall helper",
    "hapus kunci enkripsi panel dari Keychain (rahasia TOTP tidak bisa dibaca lagi)": "delete the panel encryption key from Keychain (TOTP secrets can no longer be read)",
    "hapus situs panel dari nginx; situs lain tetap dilayani": "delete the panel site from nginx; other sites are still served",
    "salinannya: {p}": "copy saved: {p}",
    "lepas tautan nginx.conf ke ~/MacPanel": "remove the nginx.conf link to ~/MacPanel",
    "pulihkan nginx.conf bawaan Homebrew (bila ada)": "restore the default Homebrew nginx.conf (if present)",
    "hapus aplikasi menu bar": "delete the menu bar app",
    "hapus pengaturan aplikasi menu bar": "delete the settings of the menu bar app",
    "hapus cache proxy npm": "delete the npm proxy cache",
    "hapus log {n}": "delete log {n}",
    "hentikan {w}": "stop {w}",
    "simpan definisi {w} ke {d}": "save the definition of {w} to {d}",
    "hentikan Docker/Colima (VM)": "stop Docker/Colima (VM)",
    "hentikan dan lepas layanan brew {s}": "stop brew service {s} and remove it from login",
    "hentikan dan lepas layanan root {s}": "stop root service {s} and remove it from startup",
    "hentikan dan hapus dnsmasq terkunci di {d}": "stop and delete the locked dnsmasq in {d}",
    "hapus /etc/resolver/{z} (nama *.{y} tidak lagi dijawab di Mac ini)": "delete /etc/resolver/{z} (*.{y} names no longer resolve on this Mac)",
    "hentikan daemon blokir port": "stop the port block daemon",
    "kembali ke aturan pf bawaan macOS; port yang terbuka lagi ke jaringan rumah: {ports}": "return to the default macOS pf rules; ports open to the home network again: {ports}",
    "kosongkan aturan blokir yang masih termuat": "clear the block rules that are still loaded",
    "lepas kunci firewall RustDesk (skrip memanggil sudo sendiri)": "remove the RustDesk firewall lock (the script calls sudo itself)",
    "backup akhir ke {bd} (backup DB, situs tanpa node_modules, backup lama, konfigurasi, catatan) lalu verifikasi": "final backup to {bd} (database backup, sites without node_modules, old backups, configuration, notes), then verify it",
    "brew uninstall {f}": "brew uninstall {f}",
    "hapus data {d}": "delete data {d}",
    "lepas CA mkcert dari Keychain (macOS meminta otorisasi)": "remove the mkcert CA from Keychain (macOS asks for authorization)",
    "hapus berkas CA mkcert": "delete the mkcert CA files",
    "hapus log worker dan cron": "delete worker and cron logs",
    "hapus pengaturan dan kredensial ~/.config/macminiops": "delete settings and credentials in ~/.config/macminiops",
    "hapus ~/MacPanel (situs, backup lama, dokumentasi, kode panel)": "delete ~/MacPanel (sites, old backups, documentation, panel code)",
    "hapus tautan {n}": "delete link {n}",
    "hentikan tailscaled (layanan sistem; akses Tailscale putus saat ini juga)": "stop tailscaled (system service; Tailscale access ends immediately)",
    # what stays
    "tidak ada": "none",
    "blokir port dari jaringan rumah (port diblokir: {ports}): daemon com.macminiops.pf-block, {files}": "port blocks from the home network (blocked ports: {ports}): daemon com.macminiops.pf-block, {files}",
    "blokir port dari jaringan rumah, termasuk RustDesk (port diblokir: {ports}): daemon com.macminiops.pf-block, {files}": "port blocks from the home network, including RustDesk (blocked ports: {ports}): daemon com.macminiops.pf-block, {files}",
    "kunci firewall RustDesk versi lama (com.macminiops.pf-rustdesk)": "the old RustDesk firewall lock (com.macminiops.pf-rustdesk)",
    "worker dan cron tetap berjalan: {w}": "workers and cron jobs keep running: {w}",
    "salinan uji tetap berjalan: {w}": "test copies keep running: {w}",
    "salinan uji berhenti; folder dan databasenya tetap ada: {w}": "test copies stop; their folders and databases stay: {w}",
    "salinan uji: foldernya ikut backup akhir, databasenya tidak: {w}": "test copies: their folders are in the final backup, their databases are not: {w}",
    "hentikan salinan uji {w}": "stop test copy {w}",
    "hapus soket salinan uji": "delete the sockets of test copies",
    "situs terisolasi tetap berjalan: {w}": "isolated sites keep running: {w}",
    "hentikan PHP terisolasi {w}": "stop the isolated PHP of {w}",
    "hapus soket situs terisolasi": "delete the sockets of isolated sites",
    "hapus berkas uji isolasi": "delete the files that test the isolation",
    "lepas daftar alamat jahat dari nginx": "take the lists of known bad addresses out of nginx",
    "hapus pemeriksa isi formulir dan catatannya": "delete what checks the contents of forms, and its log",
    "server.tar.gz di folder backup akhir (server/saved-agents)": "server.tar.gz in the final backup folder (server/saved-agents)",
    "definisi worker dan cron: {where}; skripnya di server/tasks": "worker and cron definitions: {where}; their scripts are in server/tasks",
    "LaunchAgent: {a}": "LaunchAgents: {a}",
    "{mp}: situs, backup, catatan, dan kode panel; perintah `macpanel` tetap bisa dipakai": "{mp}: sites, backups, notes, and panel code; the `macpanel` command still works",
    "{cfg}: pengaturan dan kredensial": "{cfg}: settings and credentials",
    "data database di {v}": "database data in {v}",
    "situs, tetap dilayani juga setelah nginx atau Mac dimulai ulang: tautan {link}, {conf}, {certs}": "sites, still served after nginx or the Mac restarts: the link {link}, {conf}, {certs}",
    "layanan yang sedang berjalan: {s}": "running services: {s}",
    "/etc/resolver/{z}": "/etc/resolver/{z}",
    "dnsmasq terkunci di {d}; tetap menjawab nama lokal": "the locked dnsmasq in {d}; it keeps answering local names",
    "paket Homebrew: {p}": "Homebrew packages: {p}",
    "{c}: mesin virtual Docker beserta container dan volumenya": "{c}: the Docker virtual machine with its containers and volumes",
    "berkas konfigurasi paket di {e}": "package configuration files in {e}",
    "isi {p} yang bukan buatan panel: {names}": "files in {p} that the panel did not create: {names}",
    "isi {p}: ~/MacPanel hanya tautan ke sana, dan yang dihapus tautannya": "the contents of {p}: ~/MacPanel is only a link to it, and the link is what gets deleted",
    "data database yang bukan dipasang MacPanel; tidak ikut backup, jadi tidak dihapus: {d}": "database data MacPanel did not install; it is not in the backup, so it is not deleted: {d}",
    "{n} berkas cadangan plist di {la} (tidak dijalankan)": "{n} backup plist files in {la} (not run)",
    "LaunchDaemon root yang TIDAK dilepas perintah ini, lepas dengan caranya sendiri: {d}": "Root LaunchDaemons this command does NOT remove; remove them their own way: {d}",
    # not touched
    "Tailscale dan /etc/resolver/ts.net": "Tailscale and /etc/resolver/ts.net",
    "aplikasi RustDesk": "the RustDesk app",
    "Hermes: ~/.hermes dan LaunchAgent com.macminiops.hermes-dashboard": "Hermes: ~/.hermes and LaunchAgent com.macminiops.hermes-dashboard",
    "Homebrew, mise, go, node, pnpm, composer, mkcert (biner), sqlite": "Homebrew, mise, go, node, pnpm, composer, mkcert (binary), sqlite",
    "file pribadi di luar daftar rencana": "personal files not listed in the plan",
    # plan title and notes
    "Rencana uninstall tingkat {level}: {name}": "Uninstall plan, level {level}: {name}",
    "HANYA Tailscale dihapus (akses jarak jauh lewat Tailscale berakhir)": "ONLY Tailscale is removed (remote access through Tailscale ends)",
    "panel dan integrasinya (situs tetap dilayani)": "the panel and its integrations (sites are still served)",
    "panel + aplikasi bundel dihentikan (paket dan data tetap)": "the panel, and bundled apps are stopped (packages and data stay)",
    "SEMUA: paket, data, dan ~/MacPanel dihapus setelah backup terverifikasi": "EVERYTHING: packages, data, and ~/MacPanel are deleted after a verified backup",
    "Perhatian: aplikasi Docker yang diarahkan ke proxy panel kehilangan internet. Matikan proxy-nya dulu (tab Proxy, atau `macpanel warp app off <aplikasi>`).": "Note: Docker apps that use a panel proxy lose internet access. Turn their proxy off first (Proxy tab, or `macpanel warp app off <app>`).",
    "Opsional, TIDAK ikut dihapus: {opt}. Tambahkan --with-docker-tools bila memang ingin menghapusnya.": "Optional, NOT deleted: {opt}. Add --with-docker-tools if you want to delete them.",
    "Tidak disentuh: panel, situs, database, backup, dan /etc/resolver/*.": "Not touched: the panel, sites, databases, backups, and /etc/resolver/*.",
    "Status node di Tailscale (/var/lib/tailscale) tetap; hapus perangkat ini di admin console Tailscale bila tidak dipakai lagi.": "The Tailscale node state (/var/lib/tailscale) stays; remove this device in the Tailscale admin console if you no longer use it.",
    "Tetap ada setelah tingkat ini:": "Still there after this level:",
    "Tidak disentuh:": "Not touched:",
    "INI HANYA RENCANA. Tidak ada yang diubah. Tambahkan --apply untuk menjalankan.": "THIS IS ONLY A PLAN. Nothing was changed. Add --apply to run it.",
    # execution
    "(dilewati: kode {rc})": "(skipped: code {rc})",
    "(sudah tidak ada)": "(already gone)",
    "(sudah dilepas)": "(already removed)",
    "backup terverifikasi: {d}": "verified backup: {d}",
    "GAGAL pada langkah {i}: {e}. Berhenti; langkah berikutnya tidak dijalankan.": "FAILED at step {i}: {e}. Stopped; the next steps were not run.",
    "GAGAL pada langkah {i}: {e}. Berhenti.": "FAILED at step {i}: {e}. Stopped.",
    "Hapus juga alat Docker (colima, docker, docker-compose, lima)? [y/N] ": "Also delete the Docker tools (colima, docker, docker-compose, lima)? [y/N] ",
    "MENGHAPUS SEMUANYA": "DELETE EVERYTHING",
    "MENGHAPUS TAILSCALE (akses jarak jauh berakhir)": "DELETE TAILSCALE (remote access ends)",
    "Ketik nama mesin ({h}) untuk {what}: ": "Type the machine name ({h}) to {what}: ",
    "Ketik 'uninstall' untuk melanjutkan: ": "Type 'uninstall' to continue: ",
    "nama mesin tidak cocok; dibatalkan.": "the machine name does not match; canceled.",
    "dibatalkan.": "canceled.",
    "sudo gagal; jalankan dari terminal Anda sendiri.": "sudo failed; run this from your own terminal.",
    # errors
    "mode semua aplikasi (TUN) masih terpasang, dan melepas mihomo sekarang bisa memutus internet Mac ini. Jalankan dulu: {cmd}. Setelah {dir} hilang, ulangi perintah ini": "all-apps mode (TUN) is still installed, and removing mihomo now could cut this Mac off the internet. Run this first: {cmd}. Once {dir} is gone, run this command again",
    "menolak menghapus {p}": "refusing to delete {p}",
    "menolak menghapus {p}: folder rumah atau Homebrew ada di dalamnya": "refusing to delete {p}: your home folder or Homebrew is inside it",
    "path di luar daftar yang boleh dihapus: {p}": "path is not on the list that may be deleted: {p}",
    "tingkat harus 1, 2, 3, atau 4": "the level must be 1, 2, 3, or 4",
    "tingkat 3 wajib --backup-dir (lokasi di luar ~/MacPanel)": "level 3 requires --backup-dir (a location outside ~/MacPanel)",
    "--backup-dir tidak boleh berada di dalam folder yang ikut dihapus (~/MacPanel, ~/.config/macminiops, data database)": "--backup-dir must not be inside a folder that gets deleted (~/MacPanel, ~/.config/macminiops, database data)",
    "ruang kosong di {d} kurang: perlu ±{a} GB, ada {b} GB": "not enough free space in {d}: about {a} GB needed, {b} GB available",
    "backup baru (dump database) tidak ditemukan setelah `macpanel backup`; tidak ada yang dihapus": "no new backup (database dump) was found after `macpanel backup`; nothing was deleted",
    "data ini tidak ada salinannya di backup, jadi tidak ada yang dihapus: {d}": "this data has no copy in the backup, so nothing was deleted: {d}",
    "nginx menolak konfigurasinya (pesan di atas), jadi situs tidak akan jalan lagi setelah nginx dimulai ulang. Situs panel dikembalikan; perbaiki berkas yang disebut, lalu ulangi": "nginx rejects its configuration (message above), so sites would not come back after nginx restarts. The panel site was put back; fix the file it names, then try again",
    "manifest backup tidak terbaca: {e}": "the backup manifest could not be read: {e}",
    "backup kosong": "the backup is empty",
    "verifikasi backup gagal: {f}": "backup verification failed: {f}",
    "arsip kosong: {f}": "empty archive: {f}",
    "arsip rusak {f}: {e}": "damaged archive {f}: {e}",
    "pengaturan jaringan macOS tidak terbaca": "the macOS network settings could not be read",
    "proxy sistem {s} masih menunjuk ke MacPanel": "the {s} system proxy still points to MacPanel",
    "DNS {s} belum dikembalikan ke pengaturan semula": "the {s} DNS has not been restored to its original settings",
    "DNS {s} menunjuk ke {h}, padahal dnsmasq akan dihentikan": "the {s} DNS points to {h}, but dnsmasq is about to be stopped",
    "{bad}. Belum ada layanan yang dilepas. Perbaiki di System Settings > Network, lalu ulangi": "{bad}. No service has been removed yet. Fix this in System Settings > Network, then try again",
    "menolak memindahkan {p}": "refusing to move {p}",
    "salinan {f} tidak sama dengan aslinya": "the copy of {f} does not match the original",
    "kode keluar {rc}": "exit code {rc}",
    "ada perubahan firewall yang menunggu konfirmasi; pertahankan (macpanel firewall confirm) atau tunggu dibatalkan otomatis, lalu ulangi": "a firewall change is waiting to be confirmed; keep it (macpanel firewall confirm) or wait until it is undone automatically, then try again",
    "macpanel backup gagal": "macpanel backup failed",
    "op tidak dikenal: {op}": "unknown op: {op}",
    "jangan jalankan sebagai root; sudo dipanggil per langkah": "do not run this as root; sudo is called per step",
    "sesi SSH ini lewat Tailscale: menghapus Tailscale akan memutus sesi ini di tengah jalan dan Anda tidak bisa masuk lagi dari jauh. Jalankan dari layar/keyboard Mac ini, atau tambahkan --allow-remote-cut bila memang sadar.": "this SSH session runs through Tailscale: removing it cuts this session off midway and you can no longer log in remotely. Run this at the Mac itself, or add --allow-remote-cut if you accept that.",
    "Tailscale tidak terpasang lewat Homebrew; tidak ada yang dilepas (versi aplikasi: hapus lewat Finder)": "Tailscale is not installed through Homebrew; nothing to remove (app version: delete it in Finder)",
    "{mp} tidak ada; tidak ada yang bisa dilepas": "{mp} does not exist; there is nothing to remove",
    "{mp} tidak tampak seperti instalasi MacPanel (tanpa folder server/); dibatalkan": "{mp} does not look like a MacPanel installation (no server/ folder); canceled",
}


def _compile(table):
    out = []
    for src, dst in table.items():
        parts = re.split(r"\{(\w+)\}", src)
        rx = "".join(re.escape(p) if i % 2 == 0 else f"(?P<{p}>.+?)" for i, p in enumerate(parts))
        out.append((sum(len(p) for p in parts[::2]), re.compile(rx, re.S), dst))
    return sorted(out, key=lambda x: -x[0])  # most specific pattern first


def translator(table):
    """Translator for one table of {Indonesian text: English text}."""
    patterns = _compile(table)

    def translate(text):
        """The English text, or None when the text is unknown. A part that varies is translated too when it is itself a known text."""
        if text in table and "{" not in text:
            return table[text]
        for _n, rx, dst in patterns:
            m = rx.fullmatch(text)
            if m:
                return re.sub(r"\{(\w+)\}", lambda k, m=m: "; ".join(translate(p) or p for p in m[k[1]].split("; ")), dst)
        return None

    return translate


translate = translator(EN)
