import { num, percent, share } from "./model";

export interface ShareRow { key: string; name: string; n: number; mono?: boolean }

/** Names with their number and their part of the whole. */
export function ShareList({ title, rows, none, note, of }: { title: string; rows: readonly ShareRow[]; none: string; note?: string; of?: number }) {
  const all = of ?? rows.reduce((a, r) => a + r.n, 0);
  return (
    <div className="stack-tight">
      <h3 className="h3">{title}</h3>
      {rows.length === 0 && <p className="small muted">{none}</p>}
      <ul className="list">
        {rows.map((r) => (
          <li key={r.key} className="list-row hit-row share-row">
            <span className={r.mono ? "mono" : undefined}>{r.name}</span>
            <span className="mono">{num(r.n)} <span className="muted">{percent(share(r.n, all))}</span></span>
            <span className="share" aria-hidden="true"><span style={{ width: `${share(r.n, all)}%` }} /></span>
          </li>
        ))}
      </ul>
      {note && rows.length > 0 && <p className="small muted">{note}</p>}
    </div>
  );
}
