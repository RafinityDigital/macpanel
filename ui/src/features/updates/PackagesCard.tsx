import { useState } from "react";
import { ExternalLink, FileSearch, RotateCw } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, Card, Chip, EmptyState, State, useLoad, type Tone } from "../../ui";
import { Pager, useListView } from "../list/ListTools";
import { CommandRow } from "../ui/CommandRow";
import { Fold } from "../ui/Fold";
import { useExpire } from "../ui/useExpire";
import { COMMANDS, criticalLive, fixText, fixable, isClean, live, severityKey, summary, worstFirst, type PkgAudit, type PkgCheck, type PkgProject, type PkgRow, type Severity } from "./packages";

// Icons: FileSearch = the lock files are read; ExternalLink = the published report of a hole, on another site.

const TONE: Record<Severity, Tone> = { critical: "bad", high: "warn", medium: "mute", low: "mute", "": "mute" };

/** Known security holes in the packages of all projects. */
export default function PackagesCard() {
  const t = useT();
  const admin = getRole() === "admin";
  const [fresh, setFresh] = useState(0);
  // The first visit has no stored result yet, so an admin's visit looks at once; asking the package servers is not for a viewer.
  const q = useLoad(async () => {
    if (fresh > 0) return get<PkgAudit>("/api/pkgs/audit?fresh=1");
    const got = await get<PkgAudit>("/api/pkgs/audit");
    return got.at || !admin ? got : get<PkgAudit>("/api/pkgs/audit?fresh=1");
  }, [fresh]);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const all = q.data?.projects ?? [];
  const rows = all.filter((p) => !isClean(p)).sort(worstFirst);
  const clean = all.filter(isClean);
  const critical = rows.reduce((n, p) => n + criticalLive(p), 0);
  const change = async (path: "/api/pkgs/audit/mute" | "/api/pkgs/audit/auto", body: object) => {
    setErr("");
    try {
      await post(path, body);
      setFresh(0);
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    }
  };
  return (
    <Card
      title={t("ops.vuln.title")}
      action={
        admin && (
          <button type="button" className="btn" disabled={q.loading} onClick={() => setFresh((n) => n + 1)}>
            <RotateCw size={18} aria-hidden="true" className={q.loading ? "spin" : ""} /> {t("ops.vuln.again")}
          </button>
        )
      }
    >
      <p className="small muted">{t("ops.vuln.intro")}</p>
      {q.loading && (fresh > 0 || !q.data) && <p className="small" role="status">{t("ops.vuln.busy")}</p>}
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          {err && <Alert>{err}</Alert>}
          {!q.data?.at ? (
            <EmptyState kind="off" compact icon={FileSearch} title={t("empty.vuln.never.t")} desc={t("empty.vuln.never.d")} />
          ) : all.length === 0 ? (
            <EmptyState kind="start" compact icon={FileSearch} title={t("empty.vuln.t")} desc={t("empty.vuln.d")} />
          ) : rows.length === 0 ? (
            <EmptyState kind="ok" compact title={t("empty.vuln.ok.t")} />
          ) : (
            <>
              <p>{critical > 0 ? t("ops.vuln.sumBad", { n: critical }) : t("ops.vuln.sumOk")}</p>
              <div className="stack-tight">
                {rows.map((p) => (
                  <Project key={p.path} p={p} onMute={admin ? () => void change("/api/pkgs/audit/mute", { path: p.path, on: !p.muted }) : undefined} />
                ))}
              </div>
            </>
          )}
          {rows.length > 0 && clean.length > 0 && <p className="small muted wrap-any">{t("ops.vuln.clean", { names: clean.map((p) => p.path).join(", ") })}</p>}
          {q.data && admin && (
            <div className="set-row">
              <div>
                <p id="pkg-auto">{t("ops.vuln.weekly")}</p>
                <p id="pkg-auto-d" className="small muted">{t("ops.vuln.sends")}</p>
              </div>
              <button type="button" role="switch" aria-checked={q.data.auto} aria-labelledby="pkg-auto" aria-describedby="pkg-auto-d" disabled={q.loading} className={`switch ${q.data.auto ? "on" : ""}`} onClick={() => void change("/api/pkgs/audit/auto", { on: !q.data?.auto })}>
                <span className="switch-knob" />
              </button>
            </div>
          )}
          {!!q.data?.at && <p className="small muted">{t("ops.vuln.where", { time: fmtTime(q.data.at), roots: q.data.roots.join(", ") })}</p>}
        </div>
      </State>
    </Card>
  );
}

function Project({ p, onMute }: { p: PkgProject; onMute?: () => void }) {
  const t = useT();
  const bad = criticalLive(p) > 0;
  return (
    <Fold title={p.path} meta={p.muted ? `${summary(p, t)}. ${t("ops.vuln.muted")}` : summary(p, t)}>
      {p.checks.filter((c) => c.rows.length > 0 || c.error || c.private).map((c) => <Tool key={c.tool} c={c} name={p.path} />)}
      {onMute && (bad || p.muted) && (
        <div className="row">
          <button type="button" className="btn" onClick={onMute}>
            {t(p.muted ? "ops.vuln.unmute" : "ops.vuln.mute")}<span className="sr"> {p.path}</span>
          </button>
          {!p.muted && <span className="small muted">{t("ops.vuln.muteNote")}</span>}
        </div>
      )}
    </Fold>
  );
}

function Tool({ c, name }: { c: PkgCheck; name: string }) {
  const t = useT();
  const main = live(c.rows);
  const dev = c.rows.filter((r) => r.dev);
  const how = COMMANDS[c.tool];
  return (
    <section className="stack-tight" aria-label={c.tool}>
      <h3 className="h3">{c.tool}</h3>
      {c.error && <Alert tone="warn">{t(c.at ? "ops.vuln.staleAt" : "ops.vuln.noResult", { tool: c.tool, why: errMsg(c.error), time: fmtTime(c.at) })}</Alert>}
      {main.length > 0 && <Rows rows={main} />}
      {dev.length > 0 && (
        <Fold title={t("ops.vuln.dev")} meta={t("ops.vuln.packages", { n: dev.length })}>
          <Rows rows={dev} />
        </Fold>
      )}
      {!!c.private && <p className="small muted">{t("ops.vuln.private", { n: c.private })}</p>}
      {fixable(c) && (
        <>
          <CommandRow cmd={how.cmd} label={t("ops.vuln.cmd")} name={name} />
          <p className="small muted">{t("ops.vuln.cmdNote", { file: how.file })}</p>
        </>
      )}
    </section>
  );
}

function Rows({ rows }: { rows: PkgRow[] }) {
  const lv = useListView(rows, (r) => r.name, 10);
  return (
    <>
      <ul className="uplist">{lv.view.rows.map((r) => <Row key={r.name} r={r} />)}</ul>
      <Pager lv={lv} />
    </>
  );
}

function Row({ r }: { r: PkgRow }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  return (
    <li className="uprow">
      <div className="up-main">
        <span className="mono up-name">{r.name} {r.version}</span>
        <span className="small">{t("ops.vuln.holes", { n: r.n })}. {fixText(r, t)}</span>
        {open && (
          <ul className="pkg-holes small">
            {r.holes.map((h) => (
              <li key={h.link || h.title}>
                {t(severityKey(h.severity))}:{" "}
                {h.link ? (
                  <a href={h.link} target="_blank" rel="noopener noreferrer">{h.title || h.cve} <ExternalLink size={12} aria-hidden="true" /></a>
                ) : (
                  h.title || h.cve
                )}
                {h.cve && h.title && <span className="mono muted"> {h.cve}</span>}
              </li>
            ))}
            {r.n > r.holes.length && <li className="muted">{t("ops.vuln.more", { n: r.n - r.holes.length })}</li>}
          </ul>
        )}
      </div>
      <span><Chip tone={TONE[r.severity]}>{t(severityKey(r.severity))}</Chip></span>
      <div className="up-act">
        <button type="button" className="btn" aria-expanded={open} onClick={() => setOpen(!open)}>
          {t(open ? "ops.vuln.hide" : "ops.vuln.show")}<span className="sr"> {r.name}</span>
        </button>
      </div>
    </li>
  );
}
