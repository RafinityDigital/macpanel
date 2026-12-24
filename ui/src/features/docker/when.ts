import { localeTag, t } from "../../i18n";

type Unit = "second" | "minute" | "hour" | "day" | "week" | "month" | "year";
interface Span { n: number; unit: Unit }

/** Lama waktu versi Docker CLI ("5 days", "About an hour", "Less than a second") -> jumlah dan satuannya. */
function span(s: string): Span | null {
  const m = /^(less than a|about an?|\d+) (second|minute|hour|day|week|month|year)s?$/i.exec(s.trim());
  return m ? { n: /^\d/.test(m[1]) ? Number(m[1]) : 1, unit: m[2].toLowerCase() as Unit } : null;
}
const ago = (x: Span) => new Intl.RelativeTimeFormat(localeTag(), { numeric: "always" }).format(-x.n, x.unit);
const long = (x: Span) => new Intl.NumberFormat(localeTag(), { style: "unit", unit: x.unit, unitDisplay: "long" }).format(x.n);

const NOTE: Record<string, string> = { healthy: "healthy", unhealthy: "unhealthy", "health: starting": "starting", Paused: "paused" };

/** Umur image ("3 weeks ago") dalam bahasa antarmuka. Bentuk yang tidak dikenal tampil apa adanya. */
export function dockerAgo(s: string): string {
  const m = /^(.+) ago$/.exec(s.trim());
  const x = m && span(m[1]);
  return x ? ago(x) : s;
}

/** Kolom status `docker ps` ("Up 5 days (healthy)", "Exited (1) 3 days ago") dalam bahasa antarmuka. Bentuk yang tidak dikenal tampil apa adanya. */
export function dockerStatus(s: string): string {
  const raw = s.trim();
  if (raw === "Created") return t("dev.docker.st.created");
  const up = /^Up (.+?)(?: \(([^)]+)\))?$/.exec(raw);
  if (up) {
    const x = span(up[1]);
    const note = up[2] ? NOTE[up[2]] : "";
    if (!x || note === undefined) return s;
    return t("dev.docker.st.up", { span: long(x) }) + (note ? `, ${t(`dev.docker.st.${note}`)}` : "");
  }
  const end = /^(Exited|Restarting) \((-?\d+)\) (.+) ago$/.exec(raw);
  const x = end && span(end[3]);
  return end && x ? t(end[1] === "Exited" ? "dev.docker.st.exit" : "dev.docker.st.restart", { code: end[2], ago: ago(x) }) : s;
}
