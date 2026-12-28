import { useId, useState } from "react";
import { Languages } from "lucide-react";
import { errText, post } from "../../api";
import { LOCALES, setLang, useLang, useT } from "../../i18n";

/** Language dropdown: a native <select> (accessible, keyboard, touch) with each language's own name. When signed in, the choice is saved to the account. */
export default function LanguageSelect({ signedIn = true, compact = false }: { signedIn?: boolean; compact?: boolean }) {
  const lang = useLang();
  const t = useT();
  const id = useId();
  const [err, setErr] = useState("");
  const change = (l: string) => {
    setLang(l);
    setErr("");
    if (signedIn) void post("/api/me/lang", { lang: l }).catch((e) => setErr(errText(e)));
  };
  return (
    <div className={`langsel ${compact ? "langsel-compact" : ""}`}>
      <label htmlFor={id} className={compact ? "sr" : "field-label"}>{t("lang.label")}</label>
      <span className="langsel-box">
        <Languages size={16} aria-hidden="true" className="icon" />
        <select data-own id={id} value={lang} onChange={(e) => change(e.target.value)} aria-label={t("lang.label")}>
          {Object.entries(LOCALES).map(([code, l]) => <option key={code} value={code} lang={code}>{l.native}</option>)}
        </select>
      </span>
      {err && <p className="small muted" role="alert">{t("manage.lang.fail", { err })}</p>}
    </div>
  );
}
