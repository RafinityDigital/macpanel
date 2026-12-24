import { X } from "lucide-react";
import { useT } from "../../i18n";
import { Alert } from "../../ui";

/** Hasil aksi tingkat halaman (dump, jeda, mulai). Menempel di bawah bilah atas: tombolnya sering jauh di bawah daftar, dan pesan di puncak halaman tidak terlihat dari sana.
 *  `link` menutup kalimatnya: tempat langkah berikutnya. */
export function PageNote({ note, onClose }: { note: { tone: "ok" | "bad" | "warn"; text: string; link?: { href: string; text: string } } | null; onClose: () => void }) {
  const t = useT();
  if (!note) return null;
  const close = () => {
    document.getElementById("main")?.focus({ preventScroll: true }); // tombolnya sendiri ikut hilang; tanpa ini fokus jatuh ke <body>
    onClose();
  };
  return (
    <div className="page-note">
      <Alert tone={note.tone}>{note.text}{note.link && <> <a href={note.link.href}>{note.link.text}</a>.</>}</Alert>
      <button type="button" className="btn btn-ghost btn-icon" aria-label={t("common.close")} onClick={close}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
