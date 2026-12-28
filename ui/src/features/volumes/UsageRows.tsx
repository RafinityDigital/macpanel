import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";

/**
 * The same size list for folders on the internal disk, external disks, folders that are only displayed, and memory users.
 * One row: name, a bar relative to the largest one, size, and share of the total used (`used` 0 = no share).
 * The width of the list is limited so that the bars do not span the whole screen and the numbers stay close to their names.
 */
export default function UsageRows({
  rows,
  used,
  label,
  onOpen,
}: {
  /** `path`: the folder behind the row; with `onOpen` its name becomes a button that shows what is in it. */
  rows: { name: string; bytes: number; size?: string; path?: string }[];
  used: number;
  label: string;
  onOpen?: (path: string) => void;
}) {
  const t = useT();
  const max = Math.max(1, ...rows.map((r) => r.bytes));
  const share = used > 0;
  return (
    <ul className={share ? "urows" : "urows urows-plain"} aria-label={label}>
      {rows.map((r) => {
        const pct = share ? (r.bytes / used) * 100 : 0;
        return (
          <li key={r.name} className="urow">
            <span className={share ? "urow-name mono" : "urow-name"}>
              {onOpen && r.path ? (
                <button data-read type="button" className="linklike urow-open" onClick={() => onOpen(r.path!)}>
                  {r.name}<span className="sr"> {t("system.fold.look")}</span>
                </button>
              ) : r.name}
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
