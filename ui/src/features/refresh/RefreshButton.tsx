import { useEffect } from "react";
import { RotateCw } from "lucide-react";
import { useT } from "../../i18n";
import { fmtClock } from "../../lib";
import { refreshAll, useRefreshState } from "../../refresh";

const fmtTime = (ms: number) => fmtClock(Math.floor(ms / 1000), false);

/** Mengetik di kolom isian tidak boleh memicu pintasan. */
export function typingTarget(el: EventTarget | null): boolean {
  const n = el as HTMLElement | null;
  if (!n || !n.tagName) return false;
  const tag = n.tagName.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    n.isContentEditable === true
  );
}

/** Tombol navbar: muat ulang semua data di halaman aktif. Data lama tetap tampil sampai yang baru tiba. Pintasan Shift+R. */
export default function RefreshButton() {
  const t = useT();
  const { busy, at } = useRefreshState();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        e.key !== "R" ||
        !e.shiftKey ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        e.repeat ||
        typingTarget(e.target)
      )
        return;
      if (document.querySelector('[role="dialog"]')) return;
      e.preventDefault();
      void refreshAll();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const tip = at ? t("refresh.tipAt", { time: fmtTime(at) }) : t("refresh.tip");
  return (
    <>
      <button
        className={`btn refresh-btn${busy ? " busy" : ""}`}
        onClick={() => void refreshAll()}
        aria-disabled={busy} /* bukan `disabled`: tombol yang dimatikan saat ditekan membuang fokus keyboard ke <body>; refreshAll mengabaikan panggilan ganda */
        aria-label={tip}
        title={tip}
        aria-keyshortcuts="Shift+R"
      >
        <RotateCw size={18} aria-hidden="true" />
        <span className="btn-text">
          {busy ? t("refresh.busy") : t("refresh.label")}
        </span>
      </button>
      <span className="sr" role="status" aria-live="polite">
        {!busy && at ? t("refresh.done", { time: fmtTime(at) }) : ""}
      </span>
    </>
  );
}
