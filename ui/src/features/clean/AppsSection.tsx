import { useState } from "react";
import { AppWindow, Lock, Trash2 } from "lucide-react";
import { errText, get, post } from "../../api";
import { fmtBytes } from "../../lib";
import { useT } from "../../i18n";
import { trackJob, type JobStatus } from "../../jobs";
import { Alert, Chip, ConfirmDialog, EmptyState, State, useLoad } from "../../ui";
import type { Tone } from "../../ui";
import { Fold } from "../ui/Fold";
import { useExpire } from "../ui/useExpire";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { MAX_APP_PICK, appBytes, parseApps, removableApps, scanAge, type AppRow, type AppState } from "./model";

export const APPS_PAGE = 8;

const TONE: Record<Exclude<AppState, "cask">, Tone> = { ok: "ok", root: "mute", protected: "info", unknown: "mute", procs: "warn", running: "info" };

/** Aplikasi macOS milik pengguna. Klien hanya mengirim id; CLI memindai ulang dan menolak yang tidak layak. */
export function AppsSection({ tick = 0, onDone }: { tick?: number; onDone: (output: string, status: JobStatus) => void }) {
  const t = useT();
  const q = useLoad(() => get<{ apps: unknown }>("/api/clean/apps"), [tick]);
  const raw = q.data?.apps;
  const data = parseApps(raw);
  const bad = !!q.error || (q.data !== null && raw !== null && !data);
  const rows = data?.rows ?? [];
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);
  const lv = useListView(rows, (r) => `${r.name} ${r.bundle_id}`, APPS_PAGE);
  const ok = removableApps(rows);
  const sel = [...picked].filter((id) => ok.includes(id));
  const selRows = rows.filter((r) => sel.includes(r.id));
  const now = Math.floor(Date.now() / 1000);
  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else if (n.size < MAX_APP_PICK) n.add(id);
      return n;
    });
  const kinds = (r: AppRow, action: "trash" | "keep") => [...new Set(r.leftovers.filter((l) => l.action === action).map((l) => t(`system.cl.ap.k.${l.kind}` as never)))];

  // Hanya hasil pindai baru yang mengosongkan pilihan. `tick` juga naik saat bagian lain selesai, dan itu tidak boleh menghapus centang di sini.
  // Dikosongkan saat render, bukan di useEffect (lihat CleanSection).
  const at = data?.at;
  const [pickedAt, setPickedAt] = useState(at);
  if (pickedAt !== at) {
    setPickedAt(at);
    setPicked(new Set());
  }

  const scan = () => {
    setBusy(true);
    setErr("");
    post<{ job: number }>("/api/clean/apps/scan", {})
      .then((r) =>
        trackJob(r.job, t("system.cl.ap.job"), (j) => {
          setBusy(false);
          if (j.status !== "ok") setErr(t("system.an.oneFailed"));
          setPicked(new Set());
          q.reload();
        }),
      )
      .catch((e) => {
        setErr(errText(e));
        setBusy(false);
      });
  };

  return (
    <Fold title={t("system.cl.ap.title")} meta={ok.length > 0 ? t("system.cl.foldCan", { n: ok.length, size: fmtBytes(appBytes(rows, ok)) }) : undefined}>
      <p className="small muted">{t("system.cl.ap.hint")}</p>
      <State loading={q.loading && !q.data} error={bad ? t("system.cl.ap.bad") : ""} stale={!!data} onRetry={q.reload} skeleton="rows">
        {!data ? (
          <EmptyState kind="start" compact icon={AppWindow} title={t("system.cl.ap.none")} desc={t("empty.scan.d")} action={{ label: t(busy ? "system.cl.working" : "system.cl.ap.find"), onClick: scan, disabled: busy }} />
        ) : (
          <>
            {!data.procs_ok && <Alert tone="warn">{t("system.cl.ap.procs")}</Alert>}
            {rows.length === 0 ? (
              <EmptyState kind="ok" compact title={t("system.cl.ap.empty")} />
            ) : (
              <>
                <p className="small muted">{t("system.cl.ap.meta", { age: scanAge(data.at, now), n: data.total })}</p>
                <ListSearch lv={lv} label={t("system.cl.ap.search")} hint={t("system.cl.ap.searchHint")} minItems={APPS_PAGE + 1} />
                {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
                <ul className="cgrid">
                  {lv.view.rows.map((r) => (
                    <li key={r.id} className="crow">
                      <label className={`clean-pick ${r.state === "cask" ? "is-locked" : ""}`}>
                        <input type="checkbox" checked={r.state === "ok" && picked.has(r.id)} disabled={r.state !== "ok" || (!picked.has(r.id) && picked.size >= MAX_APP_PICK)} onChange={() => toggle(r.id)} aria-label={t("system.cl.ap.pick", { label: r.name })} />
                        <span>
                          <span className="clean-name wrap-any">{r.name}</span>
                          <span className="small muted block wrap-any">
                            {r.version ? `${t("system.cl.ap.version", { v: r.version })} · ` : ""}
                            {r.path}
                          </span>
                          {r.state !== "cask" && <Chip tone={TONE[r.state]}>{t(`system.cl.ap.st.${r.state}` as never)}</Chip>}
                        </span>
                      </label>
                      <span className="mono csize">{fmtBytes(r.bytes)}</span>
                      {r.state === "cask" && (
                        <p className="small muted crow-why">
                          <Lock aria-hidden="true" size={12} /> {t("system.cl.ap.cask")} <a href="#/sistem/terpasang">{t("ops.up.page.installed")}</a>
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
                <Pager lv={lv} />
              </>
            )}
          </>
        )}
      </State>
      {ok.length > 0 && (
        <div className="sticky-bar">
          <span className="small" aria-live="polite">
            {sel.length === 0 ? t("system.cl.noneSel") : `${t("system.cl.sel", { n: sel.length, size: fmtBytes(appBytes(rows, sel)) })}`}
            {sel.length >= MAX_APP_PICK ? ` · ${t("system.cl.ap.limit", { n: MAX_APP_PICK })}` : ""}
          </span>
          <span className="row-end">
            <button className="btn btn-danger" onClick={() => setConfirm(true)} disabled={busy || sel.length === 0}>
              <Trash2 aria-hidden="true" size={16} /> {t("system.cl.ap.remove")}
            </button>
          </span>
        </div>
      )}
      {err && <Alert>{err}</Alert>}
      {confirm && (
        <ConfirmDialog
          title={t("system.cl.ap.title2", { n: sel.length })}
          word={t("system.cl.word")}
          verb={t("system.cl.ap.remove")}
          onClose={() => setConfirm(false)}
          body={
            <div className="stack">
              <p>{t("system.cl.ap.body", { n: sel.length, size: fmtBytes(appBytes(rows, sel)) })}</p>
              {selRows.map((r) => (
                <div key={r.id} className="stack">
                  <p className="clean-name wrap-any">{r.name}</p>
                  <p className="small">{t("system.cl.ap.moves")} {[t("system.cl.ap.k.app"), ...kinds(r, "trash")].join(", ")}</p>
                  {kinds(r, "keep").length > 0 && <p className="small muted">{t("system.cl.ap.keeps")} {kinds(r, "keep").join(", ")}</p>}
                </div>
              ))}
              <p className="small muted">{t("system.cl.ap.keepNote")}</p>
              <p className="small muted">{t("system.cl.ap.reauth")}</p>
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/clean/apps/remove", { ids: sel });
            setBusy(true);
            trackJob(r.job, t("system.cl.ap.jobRm"), (j) => {
              setBusy(false);
              setPicked(new Set());
              q.reload();
              onDone(j.output, j.status);
            });
          }}
        />
      )}
    </Fold>
  );
}
