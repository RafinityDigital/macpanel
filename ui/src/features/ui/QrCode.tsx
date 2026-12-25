const QUIET = 4; // white margin that the standard asks for; without it scanners often do not find the code
const MIN = 200;

/**
 * QR code from a matrix made by the server (internal/qr): one string per row, "1" = black module, margin not included.
 * Black on white in every theme: some authenticator apps do not recognise inverted colours.
 */
export function QrCode({ rows, label }: { rows: string[]; label: string }) {
  const n = rows.length + 2 * QUIET;
  const size = n * Math.ceil(MIN / n); // whole multiple: all modules are the same size and have sharp edges
  const d = rows.flatMap((r, y) => [...r.matchAll(/1+/g)].map((m) => `M${m.index + QUIET} ${y + QUIET}h${m[0].length}v1h-${m[0].length}z`)).join("");
  return (
    <svg className="qr" width={size} height={size} viewBox={`0 0 ${n} ${n}`} role="img" aria-label={label} shapeRendering="crispEdges">
      <rect width={n} height={n} fill="#fff" />
      <path d={d} fill="#000" />
    </svg>
  );
}
