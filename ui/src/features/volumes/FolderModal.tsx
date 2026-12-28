import { useEffect, useState } from "react";
import { AppWindow, ChevronRight, File as FileIcon, Folder } from "lucide-react";
import { errText, fmtTime, get } from "../../api";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { EmptyState, Modal, State } from "../../ui";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";

interface Item { name: string; dir: boolean; bytes: number; files: number; changed: number; opened: number; complete: boolean }
interface Contents { path: string; total: number; rows: Item[]; more: number; more_bytes: number; complete: boolean }

/** The result always belongs to the folder that was asked for: while another folder loads, no rows of the previous one stay behind. */
function useContents(path: string) {
  const [tick, setTick] = useState(0);
  const [res, setRes] = useState<{ path: string; data?: Contents; error?: string } | null>(null);
  useEffect(() => {
    let live = true;
    get<Contents>(`/api/sys/folder?path=${encodeURIComponent(path)}`)
      .then((data) => live && setRes({ path, data }))
      .catch((e) => live && setRes({ path, error: errText(e) }));
    return () => {
      live = false;
    };
  }, [path, tick]);
  const cur = res?.path === path ? res : null;
  return { data: cur?.data ?? null, error: cur?.error ?? "", loading: cur === null, reload: () => { setRes(null); setTick((n) => n + 1); } };
}

/** The steps from where it was opened to the current folder. */
export function trail(root: string, path: string): { label: string; path: string }[] {
  const rest = path === root ? [] : path.slice(root.length + 1).split("/");
  return [{ label: root, path: root }, ...rest.map((label, i) => ({ label, path: `${root}/${rest.slice(0, i + 1).join("/")}` }))];
}

/** What takes up the space inside a folder, one level at a time. Only looks; cleaning up stays with the cards that know what is safe to delete. */
export default function FolderModal({ root, onClose }: { root: string; onClose: () => void }) {
  const t = useT();
  const [path, setPath] = useState(root);
  const q = useContents(path);
  const name = (c: { label: string; path: string }) => (c.path === "~" ? t("ops.bkf.home") : c.label);
  return (
    <Modal title={t("system.fold.title")} onClose={onClose} wide>
      <div className="stack bk-browse">
        <nav aria-label={t("system.fold.crumbs")}>
          <ol className="bk-crumbs">
            {trail(root, path).map((c, i, all) => (
              <li key={c.path}>
                {i > 0 && <ChevronRight size={16} className="bk-sep" aria-hidden="true" />}
                {i === all.length - 1 ? (
                  <span className={`bk-here${c.path === "~" ? "" : " mono"}`} aria-current="page">{name(c)}</span>
                ) : (
                  <button data-read type="button" className="linklike bk-crumb mono" onClick={() => setPath(c.path)}>{name(c)}</button>
                )}
              </li>
            ))}
          </ol>
        </nav>
        <State loading={q.loading} error={q.error} onRetry={q.reload}>
          {q.data && <Rows key={path} data={q.data} onOpen={(n) => setPath(`${path}/${n}`)} />}
        </State>
        <p className="small muted">{t("system.fold.note")}</p>
      </div>
    </Modal>
  );
}

function Rows({ data, onOpen }: { data: Contents; onOpen: (name: string) => void }) {
  const t = useT();
  const lv = useListView<Item>(data.rows, (r) => r.name, 10);
  const when = (r: Item) => (r.opened ? t("system.fold.opened", { time: fmtTime(r.opened) }) : r.changed ? t("system.fold.changed", { time: fmtTime(r.changed) }) : "-");
  if (data.rows.length === 0) return <EmptyState kind="start" compact icon={Folder} title={t("system.fold.empty.t")} desc={t("system.fold.empty.d")} />;
  return (
    <div className="stack">
      <p>{t(data.complete ? "system.fold.total" : "system.fold.atLeast", { size: fmtBytes(data.total) })}</p>
      <ListSearch lv={lv} label={t("system.fold.search")} hint={t("system.fold.searchHint")} />
      {lv.filteredCount === 0 ? (
        <ListEmpty lv={lv} compact />
      ) : (
        <div className="tbl-wrap">
          <table className="tbl bk-tbl fold-tbl">
            <thead>
              <tr>
                <th scope="col">{t("ops.bkb.col.name")}</th>
                <th scope="col" className="col-size">{t("ops.bkb.col.size")}</th>
                <th scope="col" className="col-mod">{t("system.fold.last")}</th>
              </tr>
            </thead>
            <tbody>
              {lv.view.rows.map((r) => {
                const Icon = r.dir ? Folder : r.name.endsWith(".app") ? AppWindow : FileIcon;
                return (
                  <tr key={r.name}>
                    <td className="bk-name">
                      {r.dir ? (
                        <button data-read type="button" className="linklike bk-open" onClick={() => onOpen(r.name)}>
                          <Icon size={18} aria-hidden="true" />
                          <span className="mono">{r.name}</span>
                          <span className="sr"> {t("ops.bkb.folder")}</span>
                        </button>
                      ) : (
                        <span className="bk-flat">
                          <Icon size={18} aria-hidden="true" />
                          <span className="mono">{r.name}</span>
                        </span>
                      )}
                      <span className="small muted fold-when">{when(r)}</span>
                    </td>
                    <td className="nowrap col-size">{r.complete ? fmtBytes(r.bytes) : `≥ ${fmtBytes(r.bytes)}`}</td>
                    <td className="col-mod">{when(r)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Pager lv={lv} />
      {data.more > 0 && <p className="small muted">{t("system.fold.more", { n: data.more, size: fmtBytes(data.more_bytes) })}</p>}
    </div>
  );
}
