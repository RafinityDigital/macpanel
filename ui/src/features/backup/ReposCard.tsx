import { useState } from "react";
import { GitBranch, RotateCw } from "lucide-react";
import { errText, fmtTime, get, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, EmptyState, State, useLoad } from "../../ui";
import { Pager, useListView } from "../list/ListTools";
import { useExpire } from "../ui/useExpire";

export interface Repo { path: string; remote: string; branch: string; commits: number; oldest: number; dirty: number; stash: number; sent: number; unread: boolean; muted: boolean }

/** Something in this repository exists only on this Mac. */
export const onlyHere = (r: Repo): boolean => r.commits > 0 || r.dirty > 0 || r.stash > 0 || r.unread;
const DAY = 86400;

/** Git repositories with work that was never sent anywhere. Looks at local data only. */
export default function ReposCard() {
  const t = useT();
  const [fresh, setFresh] = useState(0);
  // The first visit has no stored result yet, so it looks at once.
  const q = useLoad(async () => {
    type R = { at: number; repos: Repo[]; roots: string[] };
    if (fresh > 0) return get<R>("/api/repos?fresh=1");
    const got = await get<R>("/api/repos");
    return got.at ? got : get<R>("/api/repos?fresh=1");
  }, [fresh]);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const all = q.data?.repos ?? [];
  const rows = all.filter(onlyHere).sort((a, b) => Number(a.muted) - Number(b.muted) || b.commits - a.commits || b.dirty - a.dirty);
  const lv = useListView(rows, (r) => r.path, 10);
  const mute = async (r: Repo) => {
    setErr("");
    try {
      await post("/api/repos/mute", { path: r.path, on: !r.muted });
      await q.reload();
    } catch (e) {
      setErr(errText(e));
    }
  };
  const facts = (r: Repo): string[] => {
    const days = Math.floor((Date.now() / 1000 - r.oldest) / DAY);
    return [
      ...(r.commits ? [days > 0 ? t("ops.repo.commitsOld", { n: r.commits, days }) : t("ops.repo.commits", { n: r.commits })] : []),
      ...(r.dirty ? [t("ops.repo.dirty", { n: r.dirty })] : []),
      ...(r.stash ? [t("ops.repo.stash", { n: r.stash })] : []),
      ...(r.unread ? [t("ops.repo.unread")] : []),
    ];
  };
  return (
    <Card
      title={t("ops.repo.title")}
      action={
        <button type="button" className="btn" disabled={q.loading} onClick={() => setFresh((n) => n + 1)}>
          <RotateCw size={18} aria-hidden="true" className={q.loading ? "spin" : ""} /> {t("ops.repo.again")}
        </button>
      }
    >
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <div className="stack">
          <p className="small muted">{t("ops.repo.intro")}</p>
          {err && <Alert>{err}</Alert>}
          {all.length === 0 ? (
            <EmptyState kind="start" compact icon={GitBranch} title={t("empty.repo.t")} desc={t("empty.repo.d")} />
          ) : rows.length === 0 ? (
            <EmptyState kind="ok" compact title={t("empty.repo.ok.t")} desc={t("ops.repo.count", { n: all.length })} />
          ) : (
            <>
              <ul className="uplist">
                {lv.view.rows.map((r) => (
                  <li key={r.path} className="uprow">
                    <div className="up-main">
                      <span className="mono up-name">{r.path}</span>
                      <span className="small">{facts(r).join(", ")}</span>
                      <span className="small muted">
                        {r.remote || t("ops.repo.noRemote")}
                        {r.sent > 0 && `, ${t("ops.repo.sent", { time: fmtTime(r.sent) })}`}
                      </span>
                    </div>
                    <span>{r.muted ? <Chip tone="mute">{t("ops.repo.muted")}</Chip> : !r.remote ? <Chip tone="warn">{t("ops.repo.local")}</Chip> : null}</span>
                    <div className="up-act">
                      {getRole() === "admin" && r.remote && r.commits > 0 && (
                        <button type="button" className="btn" onClick={() => void mute(r)}>
                          {t(r.muted ? "ops.repo.unmute" : "ops.repo.mute")}<span className="sr"> {r.path}</span>
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
              <Pager lv={lv} />
              <p className="small muted">
                {all.length > rows.length && `${t("ops.repo.rest", { n: all.length - rows.length })} `}
                {t("ops.repo.how")}
              </p>
            </>
          )}
          {q.data && <p className="small muted">{t("ops.repo.where", { roots: q.data.roots.join(", "), time: fmtTime(q.data.at) })}</p>}
        </div>
      </State>
    </Card>
  );
}
