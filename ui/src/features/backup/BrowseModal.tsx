import { useEffect, useState } from "react";
import { ChevronRight, File as FileIcon, Folder, FolderTree, HardDrive, Usb } from "lucide-react";
import { errText, fmtTime, get, post } from "../../api";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { localeTag, useT } from "../../i18n";
import { errMsg } from "../../serverText";
import { Alert, EmptyState, Modal, State } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import CopyPath from "./CopyPath";
import { crumbsOf, joinPath, parseExtract, type LsArchive, type LsEntry, type LsResponse } from "./model";

type Part = "developer" | "folders" | "dotfiles";
const PART_LABEL: Record<Part, string> = { developer: "ops.bk.devFolder", folders: "ops.bkf.title", dotfiles: "ops.bk.dotfiles" };

/**
 * The contents of an archive are read folder by folder. A result is always tied to the (backup, part, folder) that was requested: while a new folder loads,
 * the loading skeleton is shown, NOT the rows of the previous folder. The old rows used to stay visible with the address of the new folder, so a second click
 * opened an empty "MacPanel/MacPanel" and Extract took the wrong path. Responses that arrive late are dropped.
 */
function useListing(name: string, part: Part, prefix: string) {
  const key = `${name}|${part}|${prefix}`;
  const [tick, setTick] = useState(0);
  const [res, setRes] = useState<{ key: string; data?: LsResponse; error?: string } | null>(null);
  useEffect(() => {
    let live = true;
    get<LsResponse>(`/api/backups/ls?name=${encodeURIComponent(name)}&part=${part}&prefix=${encodeURIComponent(prefix)}`)
      .then((data) => live && setRes({ key, data }))
      .catch((e) => live && setRes({ key, error: errText(e) }));
    return () => {
      live = false;
    };
  }, [key, tick]); // eslint-disable-line react-hooks/exhaustive-deps
  const cur = res && res.key === key ? res : null;
  return { data: cur?.data ?? null, error: cur?.error ?? "", loading: cur === null, reload: () => { setRes(null); setTick((n) => n + 1); } };
}

/** `extra`: this backup holds extra folders. */
export default function BrowseModal({ name, extra = false, onClose }: { name: string; extra?: boolean; onClose: () => void }) {
  const t = useT();
  const [part, setPart] = useState<Part>("developer");
  const [prefix, setPrefix] = useState("");
  const [arch, setArch] = useState<LsArchive | null>(null);
  const [msg, setMsg] = useState<{ tone: "ok" | "bad"; text: string; path?: string } | null>(null);
  const [running, setRunning] = useState<string | null>(null);
  const q = useListing(name, part, prefix);
  useEffect(() => {
    if (q.data && q.data.archive.part === part) setArch(q.data.archive);
  }, [q.data, part]);
  const go = (p: string) => { setPrefix(p); setMsg(null); };
  const extract = async (path: string) => {
    setMsg(null);
    setRunning(path);
    try {
      const r = await post<{ job: number }>("/api/backups/extract", { name, part, path });
      trackJob(r.job, t("ops.bk.extractJob", { path }), (j) => {
        setRunning(null);
        if (j.status !== "ok") return setMsg({ tone: "bad", text: errMsg(j.output.trim().split("\n").filter(Boolean).pop() ?? "") || t("ops.failed") });
        const got = parseExtract(j.output);
        setMsg(got ? { tone: "ok", text: t("ops.bkb.done", { n: got.n }), path: got.path } : { tone: "ok", text: t("ops.done") });
      });
    } catch (x) {
      setRunning(null);
      setMsg({ tone: "bad", text: errText(x) });
    }
  };
  const DiskIcon = arch && arch.loc !== "internal" && arch.loc ? Usb : HardDrive;
  return (
    <Modal title={t("ops.bk.browseTitle", { name })} onClose={onClose} wide>
      <div className="stack bk-browse">
        {arch && (
          <dl className="kv bk-where">
            <div>
              <dt>{t("ops.bkb.disk")}</dt>
              <dd><span className="bk-disk"><DiskIcon size={18} aria-hidden="true" />{arch.disk || t("ops.bkl.internal")}</span></dd>
            </div>
            <div>
              <dt>{t("ops.bkb.path")}</dt>
              <dd><CopyPath path={arch.path} label={arch.file} /></dd>
            </div>
            <div>
              <dt>{t("ops.bkb.archive")}</dt>
              <dd className="small">{t("ops.bkb.archiveInfo", { size: fmtBytes(arch.size), files: arch.files.toLocaleString(localeTag()), bytes: fmtBytes(arch.bytes), at: fmtTime(arch.at) })}</dd>
            </div>
          </dl>
        )}
        <div className="seg" role="group" aria-label={t("ops.bk.section")}>
          {(["developer", ...(extra ? ["folders" as const] : []), "dotfiles"] as const).map((p) => (
            <button data-read key={p} type="button" className={`seg-btn ${part === p ? "on" : ""}`} aria-pressed={part === p} onClick={() => { setPart(p); go(""); }}>
              {t(PART_LABEL[p])}
            </button>
          ))}
        </div>
        <nav aria-label={t("ops.bkb.crumbs")}>
          <ol className="bk-crumbs">
            <li>
              {prefix === "" ? (
                <span className="bk-here" aria-current="page"><FolderTree size={16} aria-hidden="true" />{t("ops.bkb.root")}</span>
              ) : (
                <button data-read type="button" className="linklike bk-crumb" onClick={() => go("")}><FolderTree size={16} aria-hidden="true" />{t("ops.bkb.root")}</button>
              )}
            </li>
            {crumbsOf(prefix).map((c, i, all) => (
              <li key={c.path}>
                <ChevronRight size={16} className="bk-sep" aria-hidden="true" />
                {i === all.length - 1 ? (
                  <span className="bk-here mono" aria-current="page">{c.label}</span>
                ) : (
                  <button data-read type="button" className="linklike bk-crumb mono" onClick={() => go(c.path)}>{c.label}</button>
                )}
              </li>
            ))}
          </ol>
        </nav>
        {msg && (
          <Alert tone={msg.tone}>
            <span className="stack bk-result">
              <span>{msg.text}</span>
              {msg.path && <CopyPath path={msg.path} label={t("ops.bkb.resultPath")} />}
              {msg.path && <span className="small">{t("ops.bkb.onMini")}</span>}
            </span>
          </Alert>
        )}
        <State
          loading={q.loading}
          error={q.error ? errMsg(q.error) : ""}
          onRetry={q.reload}
        >
          {q.data && (
            <Listing key={`${part}|${prefix}`} data={q.data} prefix={prefix} running={running} onOpen={go} onExtract={extract} />
          )}
        </State>
        <p className="small muted">{t("ops.bkb.note", { dest: "~/MacPanel/backup/restore/" })}</p>
      </div>
    </Modal>
  );
}

function Listing({ data, prefix, running, onOpen, onExtract }: { data: LsResponse; prefix: string; running: string | null; onOpen: (p: string) => void; onExtract: (p: string) => void }) {
  const t = useT();
  const lv = useListView<LsEntry>(data.entries, (e) => e.name, 10);
  if (data.missing) return <EmptyState kind="off" compact icon={FolderTree} title={t("ops.bkb.missing")} desc={t("empty.bkb.missing.d")} />;
  if (data.entries.length === 0) return <EmptyState kind="start" compact icon={Folder} title={t("ops.bkb.empty")} desc={t("empty.bkb.empty.d")} />;
  const total = data.entries.reduce((n, e) => n + e.size, 0);
  return (
    <div className="stack">
      <p className="small muted">{t("ops.bkb.items", { size: fmtBytes(total) })}</p>
      <ListSearch lv={lv} label={t("ops.bkb.search")} hint={t("ops.bkb.searchHint")} />
      {lv.filteredCount === 0 ? (
        <ListEmpty lv={lv} compact />
      ) : (
        <div className="tbl-wrap">
          <table className="tbl bk-tbl">
            <thead>
              <tr>
                <th scope="col">{t("ops.bkb.col.name")}</th>
                <th scope="col" className="col-size">{t("ops.bkb.col.size")}</th>
                <th scope="col" className="col-mod">{t("ops.bkb.col.mod")}</th>
                <th scope="col"><span className="sr">{t("ops.col.actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {lv.view.rows.map((e) => {
                const full = joinPath(prefix, e.name);
                const Icon = e.dir ? Folder : FileIcon;
                return (
                  <tr key={e.name}>
                    <td className="bk-name">
                      {e.dir && e.ok ? (
                        <button data-read type="button" className="linklike bk-open" onClick={() => onOpen(full)}>
                          <Icon size={18} aria-hidden="true" />
                          <span className="mono">{e.name}</span>
                          <span className="sr"> {t("ops.bkb.folder")}</span>
                        </button>
                      ) : (
                        <span className="bk-flat">
                          <Icon size={18} aria-hidden="true" />
                          <span className="mono">{e.name}</span>
                          <span className="sr"> {e.dir ? t("ops.bkb.folder") : t("ops.bkb.file")}</span>
                        </span>
                      )}
                      {!e.ok && <span className="small muted bk-bad">{t("ops.bkb.unsupported")}</span>}
                    </td>
                    <td className="nowrap col-size">{fmtBytes(e.size)}</td>
                    <td className="nowrap col-mod">{fmtTime(e.mtime)}</td>
                    <td className="cell-end">
                      <button className="btn btn-sm" disabled={!e.ok || running !== null} title={e.ok ? undefined : t("ops.bkb.unsupported")} onClick={() => onExtract(full)}>
                        {running === full ? t("ops.bkb.extracting") : t("ops.bk.extract")}
                        <span className="sr"> {full}</span>
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Pager lv={lv} />
      {data.truncated && <p className="small muted">{t("ops.bkb.truncated", { n: data.entries.length.toLocaleString(localeTag()) })}</p>}
    </div>
  );
}
