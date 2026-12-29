import { post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, ConfirmDialog, EmptyState, Modal, State, useLoad } from "../../ui";
import { AUTOREMOVE_WORD, kbBytes, lockKey, type AutoremovePlan, type InvRow, type RemovePlan } from "./inventory";

/** Removes one CLI tool or Mac app. The preview comes from macpanel pkg remove --dry-run; lab repeats all checks on execution. */
export function RemovePackageDialog({ row, onClose, onDone }: { row: InvRow; onClose: () => void; onDone: (ok: boolean) => void }) {
  const t = useT();
  const q = useLoad(() => post<RemovePlan>("/api/packages/remove/preview", { name: row.name, cask: row.cask }), [row.name, row.cask]);
  const p = q.data;
  const title = t("system.inv.rm.title", { name: row.name });
  if (!p || !p.eligible) {
    return (
      <Modal title={title} onClose={onClose}>
        <div className="stack">
          <State loading={q.loading && !p} error={q.error} onRetry={q.reload}>
            {p && (
              <Alert tone="warn">
                {t("system.inv.rm.blocked")} {t(lockKey(p.protected_reason, p.block))}
                {p.used_by.length > 0 && `: ${p.used_by.join(", ")}`}
              </Alert>
            )}
          </State>
          <div className="row-end">
            <button className="btn" onClick={onClose}>
              {t("common.close")}
            </button>
          </div>
        </div>
      </Modal>
    );
  }
  return (
    <ConfirmDialog
      title={title}
      word={row.name}
      verb={t("system.inv.rm.verb")}
      body={
        <ul className="bullets">
          <li>{t("system.inv.rm.what", { name: p.name, version: p.version })}</li>
          <li>{t("system.inv.rm.size", { size: fmtBytes(kbBytes(p.size_kb)) })}</li>
          {p.keeps_data && <li>{t("system.inv.rm.keep")}</li>}
          <li>{p.orphans.length ? t("system.inv.rm.orphans", { n: p.orphans.length, names: p.orphans.map((o) => o.name).join(", ") }) : t("system.inv.rm.noOrphans")}</li>
          <li>{p.brewfile.length ? t("system.inv.rm.brewfile", { lines: p.brewfile.join(" · ") }) : t("system.inv.rm.noBrewfile")}</li>
          <li className="small muted">
            {t("system.inv.rm.cmd", { cmd: p.command })} {t("common.reauth")}
          </li>
        </ul>
      }
      onConfirm={async () => {
        const r = await post<{ job: number }>("/api/packages/remove", { name: row.name, cask: row.cask, confirm: row.name });
        trackJob(r.job, t("system.inv.rm.job", { name: row.name }), (j) => onDone(j.status === "ok"));
      }}
      onClose={onClose}
    />
  );
}

/** Cleans up orphaned libraries (brew autoremove). The preview comes from macpanel pkg autoremove --dry-run; refused when it contains a MacPanel package. */
export function AutoremoveDialog({ onClose, onDone }: { onClose: () => void; onDone: (ok: boolean) => void }) {
  const t = useT();
  const q = useLoad(() => post<AutoremovePlan>("/api/packages/autoremove/preview", {}));
  const p = q.data;
  const title = t("system.inv.ar.title");
  const list = p && (
    <ul className="bullets mono small">
      {p.items.map((i) => (
        <li key={i.name}>
          {i.name} · {fmtBytes(kbBytes(i.size_kb))}
        </li>
      ))}
    </ul>
  );
  if (!p || !p.items.length || p.blocked.length || !p.expect) {
    return (
      <Modal title={title} onClose={onClose}>
        <div className="stack">
          <State loading={q.loading && !p} error={q.error} onRetry={q.reload}>
            {p && !p.items.length && <EmptyState kind="ok" compact title={t("system.inv.ar.none")} desc={t("empty.orphan.d")} />}
            {p && p.blocked.length > 0 && (
              <>
                <Alert tone="warn">{t("system.inv.ar.blocked", { names: p.blocked.join(", ") })}</Alert>
                {list}
              </>
            )}
          </State>
          <div className="row-end">
            <button className="btn" onClick={onClose}>
              {t("common.close")}
            </button>
          </div>
        </div>
      </Modal>
    );
  }
  return (
    <ConfirmDialog
      title={title}
      word={AUTOREMOVE_WORD}
      verb={t("system.inv.ar.verb")}
      body={
        <div className="stack">
          <p>{t("system.inv.ar.body", { size: fmtBytes(kbBytes(p.total_kb)) })}</p>
          {list}
          {p.affected.length > 0 && <p className="small muted">{t("system.inv.ar.after", { names: p.affected.join(", ") })}</p>}
          <p className="small muted">{t("common.reauth")}</p>
        </div>
      }
      onConfirm={async () => {
        const r = await post<{ job: number }>("/api/packages/autoremove", { confirm: AUTOREMOVE_WORD, expect: p.expect });
        trackJob(r.job, t("system.inv.ar.job"), (j) => onDone(j.status === "ok"));
      }}
      onClose={onClose}
    />
  );
}
