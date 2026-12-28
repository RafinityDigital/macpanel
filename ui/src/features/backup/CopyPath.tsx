import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useT } from "../../i18n";

/** A path in the mono font + a copy button. A long path is cut with an ellipsis on a narrow screen, but stays complete in the title and when copied. */
export default function CopyPath({ path, label }: { path: string; label: string }) {
  const t = useT();
  const [done, setDone] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    return () => window.clearTimeout(timer.current);
  }, []);
  const copy = () => {
    void navigator.clipboard?.writeText(path).then(() => {
      setDone(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setDone(false), 2000);
    });
  };
  return (
    <span className="copy-path">
      <code className="mono small" title={path}>{path}</code>
      <button data-read type="button" className="btn btn-sm btn-icon" onClick={copy} aria-label={`${t("ops.bkb.copy")}: ${label}`} title={t("ops.bkb.copy")}>
        {done ? <Check size={16} aria-hidden="true" /> : <Copy size={16} aria-hidden="true" />}
      </button>
      <span className="sr" role="status">{done ? t("ops.bkb.copied") : ""}</span>
    </span>
  );
}
