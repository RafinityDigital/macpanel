import { useState } from "react";
import { Archive, ArchiveRestore, DatabaseBackup } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { isActive, lastLineText, trackJob, useTrackedJobs } from "../jobs";
import { fmtBytes } from "../lib";
import { ListEmpty, ListSearch, Pager, useListView, FilterTabs } from "../features/list/ListTools";
import type { Facet } from "../features/list/paging";
import { newestName } from "../features/list/paging";
import { Alert, Card, Chip, ConfirmDialog, Field, PageHead, State, sentence, useLoad } from "../ui";
import { CleanupCard, ExtrasCard } from "./BackupCleanup";
import BackupStatus, { type BackupCfg } from "../features/backup/BackupStatus";
import BrowseModal from "../features/backup/BrowseModal";
import LocationCard, { useLocations } from "../features/backup/LocationCard";
import { activeOf, backupHealth, canMove, INTERNAL, isWhole, locLabel, partsText, secretsMode, twinOf } from "../features/backup/model";
import SecretsCard, { useSecrets } from "../features/backup/SecretsCard";
import { useNoteExpire } from "../features/ui/useExpire";
import { useT } from "../i18n";
import { errMsg, failReason } from "../serverText";
import { PartialNote } from "../features/backup/PartialNote";

interface Row {
  name: string;
  at: number;
  size: number;
  files: string[];
  /** Lokasi backup ("internal" atau /Volumes/<disk>) dan apakah disknya terpasang sekarang. */
  loc: string;
  available: boolean;
  /** Folder backup ini, jalur lengkap. */
  path?: string;
  /** Mesin database yang tidak ikut (backup sebagian); tidak ada = lengkap. */
  skipped?: string[];
}

/** Sebab job gagal: baris terakhir dari `lab`, bukan seluruh log (log lengkapnya ada di Aktivitas). */
const jobReason = (out: string): string => {
  const lab = out.split("\n").filter((l) => l.startsWith("lab: ")).pop();
  return lab ? failReason(lab) : lastLineText(out);
};

const DAY = 86400;
const age = (at: number) => Date.now() / 1000 - at;
const AGE_FACETS: Facet<{ at: number }>[] = [
  { id: "baru", label: "ops.bk.age.recent", test: (r) => age(r.at) <= 7 * DAY },
  { id: "bulan", label: "ops.bk.age.month", test: (r) => age(r.at) > 7 * DAY && age(r.at) <= 30 * DAY },
  { id: "lama", label: "ops.bk.age.old", test: (r) => age(r.at) > 30 * DAY },
];

/** `sub` = "rahasia" opens the page at the Secrets in backups card. */
export default function Backups({ sub = "" }: { sub?: string }) {
  const t = useT();
  const q = useLoad(() => get<{ backups: Row[]; active: string; offsite: boolean; offsite_info?: { configured?: boolean; error?: string; dir?: string } }>("/api/backups"));
  const locs = useLocations();
  const secrets = useSecrets();
  const act = activeOf(locs.data);
  const [moveAsk, setMoveAsk] = useState(false);
  const [mine, setBusy] = useState(false);
  // Juga yang dimulai sebelum halaman ini dibuka, dari tab lain, atau dari perangkat lain.
  const running = useTrackedJobs().some((j) => isActive(j.status) && !!j.action?.startsWith("backup_run"));
  const busy = mine || running;
  const [browse, setBrowse] = useState<string | null>(null);
  const [picked, setSel] = useState<string[]>([]);
  const [delAsk, setDelAsk] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "warn" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const [cfgTick, setCfgTick] = useState(0);
  const cfg = useLoad(() => get<BackupCfg>("/api/backups/config"));
  const run = async () => {
    if (busy) return;
    setBusy(true);
    setNote(null);
    try {
      const r = await post<{ job: number }>("/api/backups/run", {});
      trackJob(r.job, t("ops.bk.job"), (j) => {
        setBusy(false);
        if (j.status === "sebagian") setNote({ tone: "warn", text: lastLineText(j.output) });
        else setNote(j.status === "ok" ? { tone: "ok", text: t("ops.bk.finished") } : { tone: "bad", text: jobReason(j.output) || t("ops.bk.failed") });
        q.reload();
      });
    } catch (x) {
      setBusy(false);
      setNote({ tone: "bad", text: errText(x) });
    }
  };
  const rows = q.data?.backups ?? [];
  // Yang terbaru ditentukan dari waktu, bukan dari posisi baris: setelah dicari/dipaginasi posisi 0 di halaman bukan lagi yang terbaru.
  // Hanya backup yang terbaca sekarang yang bisa dihapus/dipilih; yang dilindungi adalah backup UTUH terbaru di antara yang terbaca (aturan server):
  // salinan yang terputus tidak boleh mengambil perlindungan itu, sebab ia tidak bisa dipulihkan.
  const readable = rows.filter((r) => r.available);
  const newest = newestName(readable.filter(isWhole)) || newestName(readable);
  const activeId = locs.data?.active ?? q.data?.active ?? INTERNAL;
  const diskName = (id: string) => locLabel(id, t("ops.bkl.internal"));
  const twin = (r: Row) => twinOf(rows, r, activeId);
  const sel = picked.filter((n) => n !== newest && rows.some((r) => r.name === n && r.available && !twin(r)));
  const selRows = rows.filter((r) => sel.includes(r.name) && r.available && !twin(r));
  const moveSel = selRows.filter((r) => canMove(r, activeId));
  const lv = useListView(rows, (r) => `${r.name} ${r.files.join(" ")} ${partsText(r.files, t).full} ${fmtTime(r.at)}`, undefined, AGE_FACETS);
  return (
    <>
      <PageHead
        title={t("nav.backup")}
        desc={t("ops.bk.desc")}
        action={
          <>
            <a className="btn" href="#/backup/pulihkan">
              <ArchiveRestore size={18} aria-hidden="true" />
              {t("rst.open")}
            </a>
            <button className="btn btn-primary" disabled={busy} onClick={run}>
              <DatabaseBackup size={18} aria-hidden="true" />
              {busy ? t("ops.running") : t("ops.bk.runNow")}
            </button>
          </>
        }
      />
      {act && !act.mounted && <Alert tone="warn">{t("ops.bkl.missing", { name: act.id === INTERNAL ? t("ops.bkl.internal") : act.name })}</Alert>}
      {q.data && !q.data.offsite && (!act || act.kind === "internal") && (
        <Alert tone="warn">
          {q.data.offsite_info?.configured ? t("ops.bk.offsiteFail", { err: errMsg(q.data.offsite_info.error ?? "") }) : t("ops.bk.offsite")}
        </Alert>
      )}
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      {q.data ? (
        <BackupStatus rows={rows} cfg={cfg.data} copied={!!q.data.offsite} secrets={secrets.data && secretsMode(secrets.data)} onRecheck={() => { void q.reload(); void locs.reload(); }} />
      ) : (
        // Gagal dibaca harus terlihat di sini juga: kartu yang hilang mudah disangka "tidak ada masalah dengan backup".
        <Card title={t("ops.bks.title")}><State loading={q.loading} error={q.error} onRetry={q.reload}>{null}</State></Card>
      )}
      <LocationCard q={locs} legacyOffsite={q.data?.offsite_info?.configured ? (q.data.offsite_info.dir ?? "") : ""} onChanged={() => { setSel([]); q.reload(); }} />
      <SecretsCard q={secrets} last={backupHealth(rows, cfg.data).last} focus={sub === "rahasia"} running={busy} onRun={() => void run()} />
      <Schedule q={cfg} onSaved={() => setCfgTick((n) => n + 1)} />
      <Card
        title={t("ops.bk.list")}
        action={
          sel.length > 0 ? (
            <div className="row">
              {moveSel.length > 0 && <button className="btn" onClick={() => setMoveAsk(true)}>{t("ops.bkl.move", { n: moveSel.length })}</button>}
              <button className="btn btn-danger-ghost" onClick={() => setDelAsk(true)}>{t("ops.bk.delSel", { n: sel.length })}</button>
            </div>
          ) : undefined
        }
      >
        <State
          loading={q.loading && !q.data}
          error={q.error}
          stale={!!q.data}
          empty={!!q.data && rows.length === 0}
          emptyState={{ kind: "start", icon: Archive, title: t("empty.bk.t"), desc: t("empty.bk.d"), action: { label: busy ? t("ops.running") : t("empty.bk.a"), icon: DatabaseBackup, onClick: run, disabled: busy } }}
          onRetry={q.reload}
        >
          <FilterTabs lv={{ ...lv, facets: lv.facets.map((f) => ({ ...f, label: f.id === "all" ? t("list.all") : t(f.label) })) }} label={t("ops.bk.filter")} />
          <ListSearch lv={lv} label={t("ops.bk.search")} hint={t("ops.bk.searchHint")} />
          {lv.filteredCount === 0 ? <ListEmpty lv={lv} /> : (
          <div className="tbl-wrap">
            <table className="tbl tbl-stack bk-table">
              <thead>
                <tr>
                  <th scope="col"><span className="sr">{t("ops.col.select")}</span></th>
                  <th scope="col">{t("ops.col.time")}</th>
                  <th scope="col">{t("ops.col.size")}</th>
                  <th scope="col">{t("ops.bkl.col")}</th>
                  <th scope="col">{t("ops.col.contents")}</th>
                  <th scope="col"><span className="sr">{t("ops.col.actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lv.view.rows.map((r) => {
                  const dup = twin(r);
                  const why = r.name === newest ? t("ops.bk.newestNoDel") : dup ? t("ops.bk.twin", { disk: diskName(dup.loc) }) : undefined;
                  return (
                  <tr key={`${r.loc}|${r.name}`} className={r.available ? undefined : "row-off"}>
                    <td>
                      <label className="rowhit" title={why}>
                        <input type="checkbox" className="rowcheck" disabled={!!why || !r.available} checked={!why && sel.includes(r.name)} onChange={(e) => setSel((p) => (e.target.checked ? [...p, r.name] : p.filter((x) => x !== r.name)))} aria-label={r.name === newest ? t("ops.bk.newestAria", { name: r.name }) : `${t("ops.bk.pick", { name: r.name })}${why ? ` (${why})` : ""}`} />
                        {/* Hanya tampil di susunan kartu (ponsel), tempat kotak centang tanpa kata tidak jelas milik apa. */}
                        <span className="bk-pick" aria-hidden="true">{r.name === newest ? why : t("ops.col.select")}</span>
                      </label>
                    </td>
                    <td data-label={t("ops.col.time")} className="nowrap">{fmtTime(r.at)}</td>
                    <td data-label={t("ops.col.size")} className="nowrap">{fmtBytes(r.size)}</td>
                    <td data-label={t("ops.bkl.col")} className="small">
                      <span className="loc-cell">
                        <strong>{diskName(r.loc)}</strong>
                        {!r.available && <Chip tone="mute">{t("ops.bkl.notFound")}</Chip>}
                        {!isWhole(r) && <Chip tone="warn">{t("ops.bks.partial")}</Chip>}
                      </span>
                      {!isWhole(r) && <span className="small muted block">{t("ops.bks.partialNote")}</span>}
                      {dup && <span className="small muted block">{t("ops.bk.twin", { disk: diskName(dup.loc) })}</span>}
                      {r.path && <span className="mono small muted row-path" title={r.path}>{r.path}</span>}
                      <PartialNote skipped={r.skipped} />
                    </td>
                    <td data-label={t("ops.col.contents")} className="small" title={partsText(r.files, t).full}>
                      {sentence(partsText(r.files, t).short)}
                    </td>
                    <td className="cell-end">
                      {r.files.includes("developer.tar.gz") && (
                        <button className="btn btn-sm" disabled={!r.available} title={r.available ? undefined : t("ops.bkl.rowOff")} onClick={() => setBrowse(r.name)}>
                          {t("ops.bk.browse")}<span className="sr"> {t("ops.bk.ofBackup", { name: r.name })}</span>
                        </button>
                      )}
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          )}
          <Pager lv={lv} />
        </State>
      </Card>
      {/* key: pratinjau berlaku untuk satu lokasi. Server menghitung ulang di lokasi aktif saat Hapus ditekan, jadi daftar lama tidak boleh tersisa setelah lokasinya diganti. */}
      <CleanupCard key={activeId} tick={cfgTick} disk={locLabel(activeId, t("ops.bkl.internalIn"))} onChanged={() => { setSel([]); q.reload(); void locs.reload(); }} />
      <ExtrasCard />
      {delAsk && (
        <ConfirmDialog
          title={t("ops.bk.delN", { n: sel.length })}
          word={t("ops.del.word")}
          verb={t("ops.bk.delN", { n: sel.length })}
          body={
            <div className="stack">
              <p>{t("ops.bk.delBody")}</p>
              <SelList rows={selRows} name={(r) => `${fmtTime(r.at)} (${diskName(r.loc)})`} />
            </div>
          }
          onConfirm={async () => {
            await post("/api/backups/delete", { names: sel });
            setSel([]);
            setNote({ tone: "ok", text: t("ops.bk.deleted") });
            q.reload();
            void locs.reload();
          }}
          onClose={() => setDelAsk(false)}
        />
      )}
      {moveAsk && (
        <ConfirmDialog
          title={t("ops.bkl.moveTitle", { n: moveSel.length })}
          word={t("ops.bkl.moveWord")}
          verb={t("ops.bkl.moveTitle", { n: moveSel.length })}
          body={
            <div className="stack">
              <p>{t("ops.bkl.moveBody")}</p>
              <SelList rows={moveSel} name={(r) => `${fmtTime(r.at)} (${diskName(r.loc)} → ${diskName(activeId)})`} />
            </div>
          }
          onConfirm={async () => {
            const r = await post<{ job: number }>("/api/backups/move", { names: moveSel.map((x) => x.name) });
            setSel([]);
            trackJob(r.job, t("ops.bkl.moveJob"), (j) => {
              setNote(j.status === "ok" ? { tone: "ok", text: t("ops.bkl.moved") } : { tone: "bad", text: jobReason(j.output) || t("ops.bk.failed") });
              q.reload();
              locs.reload();
            });
          }}
          onClose={() => setMoveAsk(false)}
        />
      )}
      {browse && <BrowseModal name={browse} onClose={() => setBrowse(null)} />}
      <Card title={t("ops.bk.restore")}>
        <div className="rst-off">
          <p className="small">{t("ops.bk.restoreNew")}</p>
          <a className="btn" href="#/backup/pulihkan">{t("rst.open")}</a>
        </div>
        <p className="small">{t("ops.bk.restoreA")} <span className="mono">~/MacPanel/backup/restore/</span>{t("ops.bk.restoreB")}</p>
      </Card>
    </>
  );
}

/** Sasaran aksi di dialog konfirmasi: backup mana saja, bukan hanya jumlahnya. */
function SelList({ rows, name }: { rows: Row[]; name: (r: Row) => string }) {
  const t = useT();
  const MAX = 8;
  return (
    <ul className="rst-plain small">
      {rows.slice(0, MAX).map((r) => <li key={`${r.loc}|${r.name}`}>{name(r)}</li>)}
      {rows.length > MAX && <li>{t("ops.bk.part.more", { n: rows.length - MAX })}</li>}
    </ul>
  );
}

function Schedule({ q, onSaved }: { q: ReturnType<typeof useLoad<BackupCfg>>; onSaved: () => void }) {
  const t = useT();
  const [time, setTime] = useState<string | null>(null);
  const [keep, setKeep] = useState<string | null>(null);
  const [days, setDays] = useState<string | null>(null);
  const [extra, setExtra] = useState<string | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [every, setEvery] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(msg, () => setMsg(null));
  const on = enabled ?? q.data?.enabled ?? true;
  // null = belum disentuh. Kolom yang dikosongkan tetap kosong, tidak kembali ke nilai tersimpan di tengah mengetik.
  const ev = every ?? String(q.data?.every_days ?? 1);
  const tm = time ?? q.data?.time ?? "02:30";
  const k = keep ?? String(q.data?.keep ?? 7);
  const dy = days ?? String(q.data?.days ?? 0);
  const ex = extra ?? String(q.data?.extra_days ?? 0);
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      await post("/api/backups/config", { time: tm, keep: Number(k), days: Number(dy), extra_days: Number(ex), enabled: on, every_days: Number(ev) });
      setMsg({ tone: "ok", text: on ? t("ops.bk.sched.on") : t("ops.bk.sched.off") });
      setTime(null);
      setEnabled(null);
      setEvery(null);
      setKeep(null);
      setDays(null);
      setExtra(null);
      await q.reload();
      onSaved();
    } catch (x) {
      setMsg({ tone: "bad", text: errText(x) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title={t("ops.bk.sched.title")}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
        <form onSubmit={save} className="stack">
          <label className="check">
            <input type="checkbox" checked={on} onChange={(e) => setEnabled(e.target.checked)} />
            {t("ops.bk.sched.enable")}
          </label>
          {!on && <p className="callout">{t("ops.bk.sched.offNote")}</p>}
          <div className="grid2">
            <Field label={t("ops.bk.every")} hint={t("ops.bk.everyHint")}>{(id, dd) => <input id={id} aria-describedby={dd} type="number" min={1} max={30} placeholder="1" value={ev} onChange={(e) => setEvery(e.target.value)} disabled={!on} required />}</Field>
            <Field label={t("ops.bk.hour")} hint={t("ops.bk.hourHint")}>{(id, dd) => <input id={id} aria-describedby={dd} type="time" value={tm} onChange={(e) => setTime(e.target.value)} required />}</Field>
            <Field label={t("ops.bk.keep")} hint={t("ops.bk.keepHint")}>{(id, dd) => <input id={id} aria-describedby={dd} type="number" min={1} max={60} placeholder="10" value={k} onChange={(e) => setKeep(e.target.value)} required />}</Field>
            <Field label={t("ops.bk.autoDel")} hint={t("ops.bk.autoDelHint")}>{(id, dd) => <input id={id} aria-describedby={dd} type="number" min={0} max={3650} placeholder="30" value={dy} onChange={(e) => setDays(e.target.value)} required />}</Field>
            <Field label={t("ops.bk.autoDelExtra")} hint={t("ops.bk.autoDelExtraHint")}>{(id, dd) => <input id={id} aria-describedby={dd} type="number" min={0} max={3650} placeholder="7" value={ex} onChange={(e) => setExtra(e.target.value)} required />}</Field>
          </div>
          {msg && <Alert tone={msg.tone}>{msg.text}</Alert>}
          <div>
            <button className="btn" disabled={busy}>{busy ? t("ops.saving") : t("ops.bk.saveSched")}</button>
          </div>
        </form>
      </State>
    </Card>
  );
}
