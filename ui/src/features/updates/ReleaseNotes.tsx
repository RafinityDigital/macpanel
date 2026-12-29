import { useT } from "../../i18n";
import { pieces, releaseDay, type Release } from "./versions";

const KINDS = new Set(["new", "changed", "fixed", "security", "limits"]);

function Rich({ text }: { text: string }) {
  return pieces(text).map((p, i) => (p.as === "code" ? <code key={i}>{p.text}</code> : p.as === "bold" ? <strong key={i}><Rich text={p.text} /></strong> : p.text));
}

/** What changed in one version. `titled` = with its number and date above it, where nothing else names the version. */
export function ReleaseNotes({ r, lang, titled = false }: { r: Release; lang: string; titled?: boolean }) {
  const t = useT();
  const day = releaseDay(r);
  return (
    <article className="stack rel">
      {titled && (
        <h3 className="rel-head">
          {r.version} {day && <span className="small muted">{day}</span>}
        </h3>
      )}
      {r.lang && r.lang !== lang && <p className="small muted">{t(`ops.ver.only.${r.lang}`)}</p>}
      {r.intro.map((s, i) => <p key={i}><Rich text={s} /></p>)}
      {r.sections.map((s, i) => (
        <div key={i} className="stack-tight">
          <p className="h3">{KINDS.has(s.kind) ? t(`ops.ver.k.${s.kind}`) : s.title}</p>
          <ul className="bullets">
            {s.items.map((x, j) => <li key={j}><Rich text={x} /></li>)}
          </ul>
        </div>
      ))}
      {!r.lang && <p className="small muted">{t("ops.ver.without")}</p>}
    </article>
  );
}
