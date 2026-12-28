import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { useT } from "../../i18n";

// Icons: Copy/Check = copy the command, and the mark once it is copied.

/** Copies text; the state goes back after 2 seconds so that the button can be used again. */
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

/** One Terminal command that can be copied. The "Copied" mark is on its own button, not somewhere else on the page. */
export function CommandRow({ cmd, label, name }: { cmd: string; label?: string; name?: string }) {
  const t = useT();
  const { state, copy } = useCopy();
  return (
    <div className="cmd">
      {label && <p className="small">{label}</p>}
      <div className="howto-row">
        <code className="mono howto-cmd">{cmd}</code>
        <button data-read type="button" className="btn btn-sm" onClick={() => void copy(cmd)}>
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
