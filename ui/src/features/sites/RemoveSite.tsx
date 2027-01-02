import { useState } from "react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { ConfirmDialog, useLoad } from "../../ui";
import { jobFail } from "../php/reason";
import { hostOf } from "./copies";
import { finished } from "./source";

/** GET /api/sites/{name}/folder: may the folder go too, how big is it, and is there room to keep a copy first. */
interface FolderInfo { dir: string; kb: number; ok: boolean; why: "" | "none" | "outside" | "used"; users: string[]; keep: boolean; copies: string[] }

/** Deleting a site keeps its folder unless the box is ticked. The box only appears when the folder really can go. */
export function RemoveSite({ name, host, onClose, onGone }: { name: string; host: string; onClose: () => void; onGone: () => void }) {
  const t = useT();
  const q = useLoad(() => get<FolderInfo>(`/api/sites/${name}/folder`), [name]);
  const [also, setAlso] = useState(false);
  const f = q.data;
  const folder = also && !!f?.ok;
  const copies = f?.copies ?? [];
  return (
    <ConfirmDialog
      title={t("dev.sd.rmHost", { host })}
      word={name}
      verb={t(folder ? "src.rm.verb" : "dev.sd.rmSite")}
      blocked={q.loading && !f ? t("state.loading") : ""}
      body={
        <div className="stack">
          <p>{t(f?.ok ? "src.rm.body" : "dev.sd.rmBody", { host })}</p>
          {f?.ok && (
            <div>
              <label className="check">
                <input type="checkbox" checked={also} onChange={(e) => setAlso(e.target.checked)} />
                {t("src.rm.also", { size: fmtBytes(f.kb * 1024) })}
              </label>
              <p className="mono small muted wrap-any">{f.dir}</p>
              {also && <p className="small">{t(f.keep ? "src.rm.keep" : "src.rm.noKeep")}</p>}
            </div>
          )}
          {copies.length > 0 && (
            <div className="stack-tight">
              <p>{t("prv.rmSite")}</p>
              <ul className="bullets mono small">{copies.map((n) => <li key={n} className="wrap-any">{hostOf(n)}</li>)}</ul>
            </div>
          )}
          {f?.why === "used" && <p className="small muted">{t("src.rm.used", { users: f.users.join(", ") })}</p>}
        </div>
      }
      onConfirm={async () => {
        const r = await post<{ job?: number }>(`/api/sites/${name}/remove`, { confirm: name, ...(folder && { folder: true, permanent: !f.keep }), ...(copies.length > 0 && { copies }) });
        if (r?.job) { // a folder or copies: that takes longer than one request
          const j = await finished(r.job, t(folder ? "job.site_remove_folder" : "job.site_remove", { detail: name }));
          if (j.status !== "ok") throw new Error(jobFail(j.output));
        }
        onGone();
      }}
      onClose={onClose}
    />
  );
}
