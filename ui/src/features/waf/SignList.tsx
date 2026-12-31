import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { fmtTime } from "../../api";
import { useT } from "../../i18n";
import { fieldText, kindLabel } from "./body";
import { signLabel, type Sign } from "./guard";

const SHORT = 5;

/** The requests that counted against an address, the newest first. A long list opens on request, so that what can be done stays in sight below it. */
export function SignList({ signs }: { signs: readonly Sign[] }) {
  const t = useT();
  const [all, setAll] = useState(false);
  const rows = [...signs].sort((a, b) => b.t - a.t);
  return (
    <div className="stack">
      <ul className="list sign-list">
        {(all ? rows : rows.slice(0, SHORT)).map((s, i) => (
          <li key={i} className="list-row">
            <span className="stack-tight">
              <span>{s.kind ? kindLabel(s.kind) : signLabel(s.what)}</span>
              <span className="small muted wrap-any"><span className="mono">{s.path}</span>{s.kind && `, ${fieldText(s.field ?? "")}`}</span>
            </span>
            <span className="small muted">{t(s.status > 0 ? "guard.sign.at" : "guard.sign.logged", { site: s.site, time: fmtTime(s.t), status: s.status })}</span>
          </li>
        ))}
      </ul>
      {rows.length > SHORT && (
        <div className="row">
          <button data-read type="button" className="btn btn-sm px-toggle" aria-expanded={all} onClick={() => setAll(!all)}>{all ? t("db.slow.less") : t("guard.sign.all", { n: rows.length })}<ChevronDown size={16} aria-hidden="true" /></button>
        </div>
      )}
    </div>
  );
}
