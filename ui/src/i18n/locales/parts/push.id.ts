// Sentences in phone messages besides the title and body of an alert (alert.*). Only the server uses them: `make gen-api` copies them to
// internal/overview/notify_text_gen.go.
const push: Record<string, string> = {
  "push.recovered.t": "MacPanel pulih: {title}",
  "push.recovered.d": "Peringatan ini sudah tidak aktif.",
  "push.test.t": "MacPanel: uji notifikasi",
  "push.test.d": "Jika pesan ini sampai di ponsel, notifikasi berfungsi.",
  "push.auto.failed.t": "MacPanel: pembaruan otomatis gagal",
  "push.auto.done.t": "MacPanel: {n} alat diperbarui",
  "push.auto.done.t.one": "MacPanel: {n} alat diperbarui",
  "push.auto.waiting.t": "MacPanel: ada pembaruan",
  "push.auto.failed": "Gagal: {name}. Sisanya tidak dilanjutkan; periksa di halaman Pembaruan.",
  "push.auto.stopped": "Terhenti sebelum selesai; periksa di halaman Pembaruan.",
  "push.auto.installed": "Dipasang: {names}.",
  "push.auto.more": "+{n} lagi",
  "push.auto.noBackup": "Tidak ada yang dipasang karena belum ada backup baru yang berhasil.",
  "push.auto.waiting": "{n} pembaruan menunggu Anda.",
  "push.auto.waiting.one": "{n} pembaruan menunggu Anda.",
};

export default push;
