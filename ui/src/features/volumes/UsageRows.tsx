import { fmtBytes } from "../../lib";

/**
 * Daftar ukuran yang sama untuk folder disk internal, disk eksternal, folder yang hanya ditampilkan, dan pemakai memori.
 * Satu baris: nama, bilah relatif terhadap yang terbesar, ukuran, dan porsi dari total terpakai (`used` 0 = tanpa porsi).
 * Lebar daftar dibatasi supaya bilah tidak membentang selebar layar dan angka tetap dekat dengan namanya.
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
            <span className={share ? "urow-name mono" : "urow-name"} title={r.name}>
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
