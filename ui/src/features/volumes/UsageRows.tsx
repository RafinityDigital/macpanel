import { fmtBytes } from "../../lib";

/**
 * Daftar pemakaian per folder yang sama untuk disk internal dan eksternal.
 * Satu baris: nama, bilah relatif terhadap folder terbesar, ukuran, dan porsi dari total terpakai.
 * Lebar daftar dibatasi supaya bilah tidak membentang selebar layar dan angka tetap dekat dengan namanya.
 */
export default function UsageRows({
  rows,
  used,
  label,
}: {
  rows: { name: string; bytes: number }[];
  used: number;
  label: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.bytes));
  return (
    <ul className="urows" aria-label={label}>
      {rows.map((r) => {
        const pct = used > 0 ? (r.bytes / used) * 100 : null;
        return (
          <li key={r.name} className="urow">
            <span className="urow-name mono" title={r.name}>
              {r.name}
            </span>
            <span className="urow-track" aria-hidden="true">
              <span
                className="urow-fill"
                style={{ width: `${Math.max(1, (r.bytes / max) * 100)}%` }}
              />
            </span>
            <span className="urow-size mono">{fmtBytes(r.bytes)}</span>
            <span className="urow-pct small muted">
              {pct === null ? "" : pct < 1 ? "<1%" : `${Math.round(pct)}%`}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
