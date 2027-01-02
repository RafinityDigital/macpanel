import { useState } from "react";
import { get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { can } from "../../role";
import { Alert, EmptyState, Field, Form, Modal, State, useLoad, useReply } from "../../ui";
import { currentTld, useT } from "../../i18n";
import { canCopy, type Check } from "./copies";

interface BranchRow { name: string; copy: string; address: string }
export interface NewCopy { job: number; branch: string }

/** The form for a new copy. `known`: the answer of the check, when the page has it already; measuring a large site takes a while. */
export function CreateCopy({ name, host, known, onClose, onMade }: { name: string; host: string; known?: Check; onClose: () => void; onMade: (x: NewCopy) => void }) {
  const t = useT();
  const q = useLoad(async () => {
    const [check, list] = await Promise.all([known ?? get<Check>(`/api/sites/${name}/previews/check`), get<{ default: string; branches: BranchRow[] }>(`/api/sites/${name}/previews/branches`)]);
    const free = list.branches.filter((b) => !b.copy);
    // The branch that the site itself runs is rarely the one to try out, so it comes last.
    return { check, free: [...free.filter((b) => b.name !== list.default), ...free.filter((b) => b.name === list.default)] };
  }, [name]);
  const [picked, setBranch] = useState("");
  const [wanted, setData] = useState<"copy" | "empty">("copy");
  const [ticked, setFiles] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const said = useReply<"branch">({ branch: ["err.sites.copy_twice", "err.deploy.invalid_branch_name"] });
  const d = q.data;
  const b = d?.free.find((x) => x.name === picked) ?? d?.free[0];
  const db = !!d?.check.db.engine;
  const uploads = d?.check.uploads ?? 0;
  /** Why the data cannot be copied; "" = it can. */
  const noData = !d ? "" : d.check.why === "remote_db" ? t("prv.dlg.remote") : d.check.warn.includes("big_db") ? t("prv.dlg.big", { size: fmtBytes(d.check.db.bytes) }) : d.check.warn.includes("no_access") ? t(can("dbBackup", "dbUsers") ? "prv.dlg.notPicked" : "prv.dlg.noDbRight") : "";
  const data = noData || !db ? "empty" : wanted;
  const files = uploads > 0 && (ticked ?? (data === "copy" || !db)); // who starts empty wants no data of others, until they say so
  const make = async () => {
    if (!b || busy) return;
    setBusy(true);
    said.clear();
    try {
      const r = await post<{ job: number }>(`/api/sites/${name}/previews`, { branch: b.name, data, uploads: files });
      onMade({ job: r.job, branch: b.name });
    } catch (x) {
      said.fail(x);
      setBusy(false);
    }
  };
  return (
    <Modal title={t("prv.dlg.t")} onClose={onClose}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && !canCopy(d.check) && <EmptyState kind="off" compact title={t("prv.why.t")} desc={t(`prv.why.${d.check.why}`)} />}
        {d && canCopy(d.check) && !b && <EmptyState kind="off" compact title={t("prv.dlg.allUsed")} />}
        {d && canCopy(d.check) && b && (
          <Form className="stack" onSubmit={make}>
            <Field label={t("prv.dlg.branch")} hint={t("prv.dlg.branchH")} reply={said.at("branch")}>
              {(id, dd, bad) => <select id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus className="mono" value={b.name} disabled={busy} onChange={(e) => setBranch(e.target.value)}>{d.free.map((x) => <option key={x.name}>{x.name}</option>)}</select>}
            </Field>
            {b.address && <p className="small" role="status"><span className="muted">{t("prv.dlg.addr")}: </span><span className="mono wrap-any">{b.address}.{currentTld()}</span></p>}
            {db && (
              <fieldset className="loc-list pub-kinds">
                <legend className="field-label">{t("prv.dlg.data")}</legend>
                {(["copy", "empty"] as const).map((k) => (
                  <label key={k} className={`loc-opt${data === k ? " on" : ""}${k === "copy" && noData ? " off" : ""}`}>
                    <input type="radio" name="copy-data" value={k} checked={data === k} disabled={busy || (k === "copy" && !!noData)} onChange={() => { setData(k); setFiles(null); }} />
                    <span className="loc-main">
                      <strong>{k === "copy" ? t("prv.dlg.copy", { host }) : t("prv.dlg.fresh")}</strong>
                      <span className="small muted">{k === "copy" ? noData || t("prv.dlg.copyD", { size: fmtBytes(d.check.db.bytes) }) : t(d.check.kind === "wordpress" ? "prv.dlg.freshWp" : "prv.dlg.freshD")}</span>
                    </span>
                  </label>
                ))}
              </fieldset>
            )}
            {uploads > 0 && (
              <div className="checks">
                <label className="check"><input type="checkbox" checked={files} disabled={busy} onChange={(e) => setFiles(e.target.checked)} />{t("prv.dlg.files", { size: fmtBytes(uploads) })}</label>
              </div>
            )}
            {d.check.kind !== "static" && (
              <div className="stack-tight">
                <p className="field-label">{t("prv.dlg.offT")}</p>
                <ul className="bullets small">
                  <li>{t("prv.dlg.off1")}</li>
                  <li>{t("prv.dlg.off2")}</li>
                  <li>{t("prv.dlg.off3")}</li>
                </ul>
              </div>
            )}
            <p className="small muted">{t("common.reauth")}</p>
            {said.rest && <Alert>{said.rest}</Alert>}
            <div className="row-end">
              <button data-read type="button" className="btn" onClick={onClose}>{t("common.cancel")}</button>
              <button className="btn btn-primary" disabled={busy}>{busy ? t("common.processing") : t("prv.make")}</button>
            </div>
          </Form>
        )}
      </State>
    </Modal>
  );
}
