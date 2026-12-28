import { CalendarCheck } from "lucide-react";
import { get } from "../../api";
import { localeTag, useT } from "../../i18n";
import { Card, Chip, EmptyState, State, useLoad, type Tone } from "../../ui";
import { Fold } from "../ui/Fold";

// Icon: CalendarCheck = the dates were compared with today and none of them is close.

export interface SupportRow { kind: string; name: string; version: string; cycle: string; eol: string; support: string; state: "ended" | "soon" | "security" | "ok"; days: number | null; used: string[] }

const TONE: Record<SupportRow["state"], Tone> = { ended: "bad", soon: "warn", security: "mute", ok: "ok" };
const PAGE: Record<string, { href: string; tk: string }> = {
  php: { href: "#/runtime", tk: "nav.runtimes" },
  node: { href: "#/runtime", tk: "nav.runtimes" },
  python: { href: "#/runtime", tk: "nav.runtimes" },
  go: { href: "#/runtime", tk: "nav.runtimes" },
  pgsql: { href: "#/database", tk: "nav.databases" },
  mysql: { href: "#/database", tk: "nav.databases" },
  mariadb: { href: "#/database", tk: "nav.databases" },
  redis: { href: "#/aplikasi", tk: "nav.apps" },
};

/** "2026-12-31" as a date in the language of the panel; the day itself, whatever the time zone. */
export function day(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(localeTag(), { dateStyle: "medium" });
}

/** Until when the installed versions of PHP, the runtimes, the databases and Laravel get security fixes. */
export default function SupportCard() {
  const t = useT();
  const q = useLoad(() => get<{ made: string; rows: SupportRow[] }>("/api/support"));
  const rows = q.data?.rows ?? [];
  const urgent = rows.filter((r) => r.state === "ended" || r.state === "soon");
  const rest = rows.filter((r) => !urgent.includes(r));
  return (
    <Card title={t("ops.eol.title")}>
      <p className="small muted">{t("ops.eol.intro")}</p>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          {urgent.length > 0 ? <List rows={urgent} /> : <EmptyState kind="ok" compact icon={CalendarCheck} title={t("ops.eol.calm")} />}
          {rest.length > 0 && (
            <Fold title={t("ops.eol.rest")} meta={t("ops.eol.count", { n: rest.length })}>
              <List rows={rest} />
            </Fold>
          )}
          {q.data && <p className="small muted">{t("ops.eol.source", { date: day(q.data.made) })}</p>}
        </div>
      </State>
    </Card>
  );
}

function List({ rows }: { rows: SupportRow[] }) {
  const t = useT();
  const who = (u: string): string => {
    if (u === ":default") return t("ops.eol.default");
    if (u === ":server") return t("ops.eol.server");
    const paused = / \(dijeda\)$/.exec(u);
    return paused ? t("ops.eol.paused", { name: u.slice(0, paused.index) }) : u;
  };
  const when = (r: SupportRow): string => {
    if (!r.eol) return t("ops.eol.open");
    if (r.state === "ended") return t("ops.eol.ended", { date: day(r.eol) });
    return r.state === "soon" && r.days !== null ? t("ops.eol.untilDays", { date: day(r.eol), n: r.days }) : t("ops.eol.until", { date: day(r.eol) });
  };
  return (
    <ul className="uplist">
      {rows.map((r) => {
        const page = PAGE[r.kind];
        return (
          <li key={`${r.kind} ${r.version}`} className="uprow">
            <div className="up-main">
              <span className="up-name">{r.name} <span className="mono">{r.version}</span></span>
              <span className="small">{when(r)}</span>
              <span className="small muted wrap-any">
                {r.used.length > 0 ? t("ops.eol.used", { names: r.used.map(who).join(", ") }) : t("ops.eol.unused")}
                {r.kind === "laravel" && r.state !== "ok" && `. ${t("ops.eol.laravel")}`}
              </span>
            </div>
            <span><Chip tone={TONE[r.state]}>{t(`ops.eol.st.${r.state}`)}</Chip></span>
            <div className="up-act">
              {page && r.state !== "ok" && (
                <a className="btn" href={page.href}>
                  {t("ops.up.openPage", { page: t(page.tk) })}<span className="sr"> {r.name} {r.cycle}</span>
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
