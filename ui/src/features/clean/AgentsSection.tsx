import { useState } from "react";
import { CalendarOff, Trash2 } from "lucide-react";
import { post } from "../../api";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { Alert, Chip, ConfirmDialog, EmptyState } from "../../ui";
import { Fold } from "../ui/Fold";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { LockedWhy } from "./LockedWhy";
import { orphanIds, type AgentScan } from "./model";

export const AGENTS_PAGE = 8;

/** Orphaned scheduled jobs. The client sends only an id and an action; the CLI scans again and refuses anything that is not orphaned. */
export function AgentsSection({
  data,
  reload,
  onDone,
}: {
  data: AgentScan;
  reload: () => void;
  onDone: (output: string, status: JobStatus) => void;
}) {
  const t = useT();
  const rows = data.rows;
  const ok = orphanIds(rows);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<"disable" | "trash" | null>(null);
  const [showAll, setShowAll] = useState(false);
  const visible = showAll ? rows : rows.filter((r) => r.state === "orphan");
  const hidden = rows.length - visible.length;
  const lv = useListView(
    visible,
    (r) => `${r.label} ${r.program}`,
    AGENTS_PAGE,
  );
  const sel = [...picked].filter((id) => ok.includes(id));
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <Fold title={t("system.cl.ag.title")} meta={ok.length > 0 ? String(ok.length) : undefined}>
      <p className="small muted">{t("system.cl.ag.hint")}</p>
      {data.unreadable && (
        <Alert tone="warn">{t("system.cl.ag.unreadable")}</Alert>
      )}
      <p className="small muted">
        {t("system.cl.ag.meta", { n: data.total, o: ok.length })}
      </p>
      {hidden > 0 || showAll ? (
        <p className="small">
          <button data-read
            className="btn btn-sm btn-wrap"
            onClick={() => setShowAll((v) => !v)}
            aria-pressed={showAll}
          >
            {showAll
              ? t("system.cl.ag.hideOthers")
              : t("system.cl.ag.showAll", { n: rows.length - ok.length })}
          </button>
        </p>
      ) : null}
      {visible.length === 0 ? (
        <EmptyState kind="ok" compact title={t("system.cl.ag.none")} />
      ) : (
        <>
          <ListSearch
            lv={lv}
            label={t("system.cl.ag.search")}
            hint={t("system.cl.ag.searchHint")}
            minItems={AGENTS_PAGE + 1}
          />
          {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
          <ul className="cgrid">
            {lv.view.rows.map((r) => (
              <li key={r.id} className="crow">
                <label className={`clean-pick ${r.state === "orphan" ? "" : "is-locked"}`}>
                  <input
                    type="checkbox"
                    checked={r.state === "orphan" && picked.has(r.id)}
                    disabled={r.state !== "orphan"}
                    onChange={() => toggle(r.id)}
                    aria-label={t("system.cl.ag.pick", { label: r.label })}
                  />
                  <span>
                    <span className="clean-name mono wrap-any">{r.label}</span>
                    <span className="small muted block wrap-any">
                      {r.program
                        ? t("system.cl.ag.program", { path: r.program })
                        : t("system.cl.ag.noProgram")}
                    </span>
                    {r.state === "orphan" ? (
                      <Chip tone="warn">{t("system.cl.ag.st.orphan")}</Chip>
                    ) : (
                      <LockedWhy>{t(`system.cl.ag.st.${r.state}` as never)}</LockedWhy>
                    )}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <Pager lv={lv} />
        </>
      )}
      {ok.length > 0 && (
        <div className="sticky-bar">
          <span className="small" id="ag-state" aria-live="polite">
            {sel.length === 0
              ? t("system.cl.noneSel")
              : t("system.cl.selN", { n: sel.length })}
          </span>
          <span className="row-end">
            <button
              className="btn"
              onClick={() => setConfirm("disable")}
              disabled={busy || sel.length === 0}
            >
              <CalendarOff aria-hidden="true" size={16} />{" "}
              {t("system.cl.ag.disable")}
            </button>
            <button
              className="btn btn-danger" aria-describedby="ag-state"
              onClick={() => setConfirm("trash")}
              disabled={busy || sel.length === 0}
            >
              <Trash2 aria-hidden="true" size={16} /> {t("system.cl.ag.trash")}
            </button>
          </span>
        </div>
      )}
      {confirm && (
        <ConfirmDialog
          title={t(
            confirm === "disable"
              ? "system.cl.ag.title2d"
              : "system.cl.ag.title2t",
            { n: sel.length },
          )}
          word={t("system.cl.word")}
          verb={t(
            confirm === "disable"
              ? "system.cl.ag.disable"
              : "system.cl.ag.trash",
          )}
          onClose={() => setConfirm(null)}
          body={
            <div className="stack">
              <p>
                {t(
                  confirm === "disable"
                    ? "system.cl.ag.bodyD"
                    : "system.cl.ag.bodyT",
                  { n: sel.length },
                )}
              </p>
              <ul className="bullets">
                {rows
                  .filter((r) => sel.includes(r.id))
                  .slice(0, 8)
                  .map((r) => (
                    <li key={r.id} className="mono wrap-any">
                      {r.label}
                    </li>
                  ))}
              </ul>
              {sel.length > 8 && (
                <p className="small muted">
                  {t("system.cl.more", { n: sel.length - 8 })}
                </p>
              )}
              <p className="small muted">{t("system.cl.ag.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/clean/agents/act", {
              action: confirm,
              ids: sel,
            });
            setBusy(true);
            trackJob(r.job, t("system.cl.ag.job"), (j) => {
              setBusy(false);
              setPicked(new Set());
              reload();
              onDone(j.output, j.status);
            });
          }}
        />
      )}
    </Fold>
  );
}
