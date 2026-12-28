import { X } from "lucide-react";
import { useT } from "../../i18n";
import { Alert } from "../../ui";

/** Result of a page-level action (dump, pause, start). Sticks below the top bar: the button is often far down the list, and a message at the top of the page
 *  cannot be seen from there.
 *  `link` ends the sentence: the place of the next step. */
export function PageNote({ note, onClose }: { note: { tone: "ok" | "bad" | "warn"; text: string; link?: { href: string; text: string } } | null; onClose: () => void }) {
  const t = useT();
  if (!note) return null;
  const close = () => {
    document.getElementById("main")?.focus({ preventScroll: true }); // the button itself disappears too; without this the focus falls to <body>
    onClose();
  };
  return (
    <div className="page-note">
      <Alert tone={note.tone}>{note.text}{note.link && <> <a href={note.link.href}>{note.link.text}</a>.</>}</Alert>
      <button data-read type="button" className="btn btn-ghost btn-icon" aria-label={t("common.close")} onClick={close}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
