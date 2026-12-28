import { columnLabel, num } from "./model";

export interface Part { label: string; tone: "main" | "soft" | "bad" }

/** Columns over time, each made of up to two parts. The numbers are in the list itself, so a screen reader and the mouse get the same text. */
export function Bars({ days, parts, rows }: { days: number; parts: readonly Part[]; rows: readonly { t: number; n: readonly number[] }[] }) {
  const max = Math.max(1, ...rows.map((r) => r.n.reduce((a, b) => a + b, 0)));
  const every = Math.ceil(rows.length / 7); // room for seven labels on a phone
  return (
    <div className="stack-tight">
      <ul className="legend">{parts.map((p) => <li key={p.label}><span className={`cols-key cols-${p.tone}`} aria-hidden="true" />{p.label}</li>)}</ul>
      <ul className="cols">
        {rows.map((r, i) => {
          const text = `${columnLabel(r.t, days)}: ${parts.map((p, k) => `${p.label} ${num(r.n[k])}`).join(", ")}`;
          return (
            <li key={r.t} title={text}>
              <span className="sr">{text}</span>
              <span className="cols-bar" aria-hidden="true">{parts.map((p, k) => <span key={p.label} className={`cols-${p.tone}`} style={{ height: `${(r.n[k] / max) * 100}%` }} />)}</span>
              <span className="cols-x" aria-hidden="true">{i % every === 0 ? columnLabel(r.t, days) : ""}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
