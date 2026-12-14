import { useMemo, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { errText, fmtTime, get, post } from "../api";
import { trackJob } from "../jobs";
import { Alert, Card, Chip, ConfirmDialog, PageHead, State, useLoad } from "../ui";
import { useT } from "../i18n";
import { FacetBar, ListSearch, Pager, useListView } from "../features/list/ListTools";
import { TAB_KINDS, bulkLibs, canPin, majorApp, rowsFor, tabCounts, upTarget, type Tab, type U } from "../features/updates/model";

interface Resp {
  updates: U[];
  pins: string[];
  errors: string[];
  checked: number;
}

export default function Updates() {
  const t = useT();
  // Server menyimpan hasil cek 30 menit; tombol Cek sekarang dan selesai memperbarui meminta cek segar (?fresh=1).
  const fresh = useRef(false);
  const { data, error, loading, reload } = useLoad(() => {
    const f = fresh.current;
    fresh.current = false;
    return get<Resp>(f ? "/api/updates?fresh=1" : "/api/updates");
  });
  const recheck = () => {
    fresh.current = true;
    void reload();
  };
  const [tab, setTab] = useState<Tab>("all");
  const [pick, setPick] = useState<U | "libs" | null>(null);
  const [pin, setPin] = useState<U | null>(null);
  const items = useMemo(() => data?.updates ?? [], [data]);
  const counts = useMemo(() => tabCounts(items), [items]);
  const facets = [{ id: "all", label: t("ops.up.k.all"), count: counts.all }, ...TAB_KINDS.map((k) => ({ id: k, label: t(`ops.up.k.${k}`), count: counts[k] }))];
  const active: Tab = facets.some((f) => f.id === tab && (f.count > 0 || f.id === "all")) ? tab : "all";
  return (
    <>
      <PageHead
        title={t("nav.updates")}
        desc={t("ops.up.desc")}
        action={
          <button className="btn" onClick={recheck} disabled={loading}>
            <RefreshCw size={18} aria-hidden="true" className={loading ? "spin" : ""} />
            {loading ? t("ops.checking") : t("ops.up.recheck")}
          </button>
        }
      />
      {data && data.errors.length > 0 && <Alert tone="warn">{t("ops.up.errors", { list: data.errors.join(", ") })}</Alert>}
      <Card title={t("ops.up.available")}>
        <State loading={loading && !data} error={error} empty={!!data && items.length === 0} emptyText={t("ops.up.empty")} onRetry={reload}>
          <FacetBar facets={facets} value={active} onChange={(id) => setTab(id as Tab)} label={t("ops.up.filter")} />
          <UpdateList key={active} tab={active} items={items} onPick={setPick} onPin={setPin} onLibs={() => setPick("libs")} onOpenLibs={() => setTab("lib")} />
          {data && <p className="small muted">{t("ops.up.checked", { time: fmtTime(data.checked), pins: data.pins.length ? data.pins.join(", ") : t("ops.none") })}</p>}
        </State>
      </Card>
      {pick && <UpgradeDialog pick={pick} items={items} onClose={() => setPick(null)} onDone={recheck} />}
      {pin && <PinDialog u={pin} onClose={() => setPin(null)} onDone={recheck} />}
    </>
  );
}

function UpdateList({ tab, items, onPick, onPin, onLibs, onOpenLibs }: { tab: Tab; items: U[]; onPick: (u: U) => void; onPin: (u: U) => void; onLibs: () => void; onOpenLibs: () => void }) {
  const t = useT();
  const rows = useMemo(() => rowsFor(items, tab), [items, tab]);
  const lv = useListView(rows, (u) => `${u.name} ${u.from} ${u.to} ${u.kind} ${u.source}`);
  const libs = bulkLibs(items);
  const hiddenLibs = items.filter((u) => u.kind === "lib").length;
  return (
    <>
      {tab === "newver" && <p className="small muted">{t("ops.up.nvHint")}</p>}
      {tab === "lib" && (
        <div className="stack">
          <p className="small muted">{t("ops.up.libHint")}</p>
          <div className="row">
            <button className="btn btn-primary" onClick={onLibs} disabled={libs.ok.length === 0}>
              {t("ops.up.libAll", { n: libs.ok.length })}
            </button>
            {libs.major.length > 0 && <Chip tone="bad">{t("ops.up.libMajor", { n: libs.major.length })}</Chip>}
          </div>
        </div>
      )}
      {tab === "all" && hiddenLibs > 0 && (
        <p className="small muted">
          {t("ops.up.libsHidden", { n: hiddenLibs })}{" "}
          <button className="btn btn-sm" onClick={onOpenLibs}>
            {t("ops.up.libsOpen")}
          </button>
        </p>
      )}
      <ListSearch lv={lv} label={t("ops.up.search")} hint={t("ops.up.searchHint")} />
      {rows.length === 0 ? (
        <p className="muted">{tab === "all" ? t("ops.up.empty") : t("ops.up.emptyTab", { kind: t(`ops.up.k.${tab}`) })}</p>
      ) : lv.filteredCount === 0 ? (
        <p className="muted">{t("ops.up.noneMatch")}</p>
      ) : (
        <ul className="uplist">
          {lv.view.rows.map((u) => (
            <li key={`${u.source}:${u.name}`} className="uprow">
              <div className="up-main">
                <span className="mono up-name">{u.name}</span>
                <span className="small muted block">
                  {t(`ops.up.k.${u.kind}`)} · {t(`ops.up.src.${u.source}`)}
                </span>
                <div className="row">
                  {u.pinned && <Chip tone="warn">{t("ops.up.pin")}</Chip>}
                  {u.major && <Chip tone="bad">{t("ops.up.major")}</Chip>}
                  {!u.major && u.note && u.note !== "pinned" && <Chip tone="mute">{t(`ops.up.n.${u.note}`)}</Chip>}
                  {u.kind === "panel" && !!u.behind && <Chip tone="mute">{t("ops.up.behind", { n: u.behind })}</Chip>}
                </div>
              </div>
              <span className="mono up-ver">{u.kind === "newver" ? t("ops.up.available2", { to: u.to }) : `${u.from} → ${u.to}`}</span>
              <div className="up-act">
                {u.upgradable ? (
                  <button className={u.kind === "newver" ? "btn btn-primary" : "btn"} onClick={() => onPick(u)}>
                    {u.kind === "newver" ? t("ops.up.install") : t("ops.up.upgrade")}
                    <span className="sr"> {u.name}</span>
                  </button>
                ) : u.kind === "panel" ? (
                  <code className="small">make deploy</code>
                ) : u.kind === "lib" ? null : (
                  <button className="btn" disabled>
                    {t("ops.up.upgrade")}
                    <span className="sr"> {u.name}</span>
                  </button>
                )}
                {canPin(u) && (
                  <button className="btn btn-sm" onClick={() => onPin(u)}>
                    {u.pinned ? t("ops.up.unpinBtn") : t("ops.up.pinBtn")}
                    <span className="sr"> {u.name}</span>
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <Pager lv={lv} />
    </>
  );
}

function UpgradeDialog({ pick, items, onClose, onDone }: { pick: U | "libs"; items: U[]; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const libs = bulkLibs(items);
  const target = pick === "libs" ? "lib:all" : upTarget(pick);
  const nv = pick !== "libs" && pick.kind === "newver";
  const title = pick === "libs" ? t("ops.up.libTitle") : nv ? t("ops.up.nvTitle", { name: pick.name }) : t("ops.up.title", { name: pick.name });
  return (
    <ConfirmDialog
      title={title}
      word={target}
      verb={nv ? t("ops.up.install") : t("ops.up.upgrade")}
      body={
        pick === "libs" ? (
          <>
            <p>{t("ops.up.libBody", { n: libs.ok.length, names: libs.ok.map((u) => u.name).join(", ") })}</p>
            {libs.major.length > 0 && <p className="alert alert-warn">{t("ops.up.libSkipped", { n: libs.major.length, names: libs.major.map((u) => u.name).join(", ") })}</p>}
          </>
        ) : nv ? (
          <p>{t(pick.source === "mise" ? "ops.up.nvBodyMise" : "ops.up.nvBodyPhp", { name: pick.name, to: pick.to })}</p>
        ) : (
          <>
            <p>{t(pick.kind === "app" ? "ops.up.bodyApp" : "ops.up.body", { from: pick.from, to: pick.to })}</p>
            {pick.pinned && <p className="alert alert-warn">{t("ops.up.pinned")}</p>}
            {pick.note === "restart" && <p className="alert alert-warn">{pick.kind === "app" ? t("ops.up.restartApp") : t("ops.up.restartService")}</p>}
            {majorApp(pick) && <p className="alert alert-warn">{t("ops.up.majorApp", { from: pick.from, to: pick.to })}</p>}
          </>
        )
      }
      onConfirm={async () => {
        try {
          const r = await post<{ job: number }>("/api/updates/apply", { target, confirm: target, allow_pinned: pick !== "libs" && pick.pinned, allow_major: pick !== "libs" && majorApp(pick) });
          trackJob(r.job, title, onDone);
        } catch (x) {
          throw new Error(errText(x));
        }
      }}
      onClose={onClose}
    />
  );
}

function PinDialog({ u, onClose, onDone }: { u: U; onClose: () => void; onDone: () => void }) {
  const t = useT();
  const on = !u.pinned;
  const title = on ? t("ops.up.pinTitle", { name: u.name }) : t("ops.up.unpinTitle", { name: u.name });
  return (
    <ConfirmDialog
      title={title}
      word={u.name}
      verb={on ? t("ops.up.pinDo") : t("ops.up.unpinDo")}
      body={<p>{on ? t("ops.up.pinBody", { name: u.name }) : t("ops.up.unpinBody", { name: u.name })}</p>}
      onConfirm={async () => {
        try {
          const r = await post<{ job: number }>("/api/updates/pin", { name: u.name, pin: on });
          trackJob(r.job, title, onDone);
        } catch (x) {
          throw new Error(errText(x));
        }
      }}
      onClose={onClose}
    />
  );
}
