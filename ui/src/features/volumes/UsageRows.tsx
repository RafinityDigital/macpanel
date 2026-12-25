import { fmtBytes } from "../../lib";

/**
 * The same size list for folders on the internal disk, external disks, folders that are only displayed, and memory users.
 * One row: name, a bar relative to the largest one, size, and share of the total used (`used` 0 = no share).
 * The width of the list is limited so that the bars do not span the whole screen and the numbers stay close to their names.
 */
export default function UsageRows({
  rows,
  used,
  label,
}: {
  rows: { name: string; bytes: number; size?: string }[];
  used: number;
  label: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.bytes));
  const share = used > 0;
  return (
    <ul className={share ? "urows" : "urows urows-plain"} aria-label={label}>
      {rows.map((r) => {
        const pct = share ? (r.bytes / used) * 100 : 0;
        return (
          <li key={r.name} className="urow">
            <span className={share ? "urow-name mono" : "urow-name"}>
              {r.name}
            </span>
            <span className="urow-track" aria-hidden="true">
              <span
                className="urow-fill"
                style={{ width: `${Math.max(1, (r.bytes / max) * 100)}%` }}
              />
            </span>
            <span className="urow-size mono">{r.size ?? fmtBytes(r.bytes)}</span>
            {share && <span className="urow-pct small muted">{pct < 1 ? "<1%" : `${Math.round(pct)}%`}</span>}
          </li>
        );
      })}
    </ul>
  );
}
