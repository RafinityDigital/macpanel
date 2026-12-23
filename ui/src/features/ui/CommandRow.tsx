import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useT } from "../../i18n";

// Ikon: Copy/Check = salin perintah dan tandanya bila sudah tersalin.

/** Salin teks; keadaannya kembali semula setelah 2 detik supaya tombol bisa dipakai lagi. */
export function useCopy() {
  const [state, setState] = useState<"" | "ok" | "fail">("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    return () => window.clearTimeout(timer.current);
  }, []);
  const copy = async (text: string) => {
    window.clearTimeout(timer.current);
    try {
      await navigator.clipboard.writeText(text);
      setState("ok");
      timer.current = window.setTimeout(() => setState(""), 2000);
    } catch {
      setState("fail");
    }
  };
  return { state, copy };
}

/** Satu perintah Terminal yang bisa disalin. Tanda "Tersalin" ada di tombolnya sendiri, bukan di tempat lain di halaman. */
export function CommandRow({ cmd, label, name }: { cmd: string; label?: string; name?: string }) {
  const t = useT();
  const { state, copy } = useCopy();
  return (
    <div className="cmd">
      {label && <p className="small">{label}</p>}
      <div className="howto-row">
        <code className="mono howto-cmd">{cmd}</code>
        <button type="button" className="btn btn-sm" onClick={() => void copy(cmd)}>
          {state === "ok" ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
          {t(state === "ok" ? "cmd.copied" : "cmd.copy")}
          <span className="sr"> {[name, label].filter(Boolean).join(": ") || cmd}</span>
        </button>
      </div>
      <p className={state === "fail" ? "small" : "sr"} role="status">
        {state === "ok" ? t("cmd.copied") : state === "fail" ? t("system.clipFail") : ""}
      </p>
    </div>
  );
}
