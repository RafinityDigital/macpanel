// What the forms share: what a field still needs, and why the main button is disabled. {what} is a list of field names inside the sentence.
const form: Record<string, string> = {
  "form.required": "Wajib diisi.",
  "form.lacks": "Belum lengkap: {what}.",
  "form.valid": "{what} yang benar",
  "form.ready": "Isian sudah lengkap.",
  "form.clean": "Belum ada perubahan.",
  "form.unsaved": "Ada perubahan yang belum disimpan.",
  "form.range": "Isi angka {lo} sampai {hi}.",
  "confirm.differs": "Belum sama dengan {word}.",
  "confirm.lack": "ketik ulang {word}",
  "form.above": "Belum bisa dijalankan. Alasannya ada di atas.",
  "form.ack": "persetujuan Anda",
};

export default form;
