import { useState } from "react";
import { ChevronDown, Download, FlaskConical, Pencil, Play, Plug, Plus, Route, Square, Trash2, Unplug } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, ConfirmDialog, EmptyState, Field, Modal, sentence, type Tone } from "../../ui";
import { ActionNote } from "../ui/ActionNote";
import { focusIn, useStep } from "../ui/useStep";
import AddConnection from "./AddConnection";
import EditConnection from "./EditConnection";
import ServerPicker from "./ServerPicker";
import SourceFacts from "./SourceFacts";
import WarpDetail from "./WarpDetail";
import { liveState, sameIp, type EgressSource, type EgressStatus, type EgressTest } from "./egressModel";
import { fullTunnel, phase, PHASE_TONE, type WarpStatus } from "./model";
import { isUsing, moving } from "./moving";
import { carriesProxy, isReady, needsAttention, proxyView, rowState, sourceName } from "./proxyModel";
import { typeList } from "./serverModel";
import { tunEngaged, type TunStatus } from "./tunModel";
import { turnOff } from "./turnOff";
import { useTurningOn } from "./turnOnAll";
import { useAct } from "./useAct";

// Icons: Route = outgoing path, Play/Square = start/stop, Plug/Unplug = connect/disconnect WARP, FlaskConical = test, Plus = add, Download = install a package,
// Trash2 = remove, Pencil = edit, ChevronDown = open the details.

const TONE = { ready: "ok", starting: "warn", connecting: "warn", stopped: "mute", missing: "bad", failing: "bad" } as const;

const ROW_TONE = { old: "mute", exposed: "warn", used: "ok", chosen: "info", ready: "mute" } as const;

/** All connections in one list; a new type only needs one more branch in describe() and the content of its details. */
export default function ConnectionsCard({ w, e, tun, onAllApps, reload }: { w: WarpStatus; e: EgressStatus; tun: TunStatus | null; onAllApps: () => void; reload: () => Promise<unknown> }) {
  const t = useT();
  const { busy: own, note, setNote, act } = useAct(reload);
  // The connection is not changed while All apps is being turned on and checked through the current connection.
  const turning = useTurningOn();
  const busy = own || (turning ? "trial" : "");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [test, setTest] = useState<EgressTest | null>(null);
  const adding = useStep();
  const [edit, setEdit] = useState<EgressSource | null>(null);
  const [blocked, setBlocked] = useState<EgressSource | null>(null);
  const [blockedErr, setBlockedErr] = useState("");
  const [blockedBusy, setBlockedBusy] = useState(false);
  const [del, setDel] = useState<EgressSource | null>(null);
  const [pw, setPw] = useState("");
  const v = proxyView(w, e, tun);

  const describe = (s: EgressSource) => {
    if (s.kind === "warp") return t("egress.d.warp");
    if (s.kind === "tor") return t("egress.d.tor");
    if (s.kind === "old") return t("proxy.old.d");
    if (s.kind === "proxy" && s.count === 1 && s.server) return t("proxy.d.one", { type: typeList(s.types), host: s.server.host ?? "" });
    if (s.kind === "proxy") return t(s.mode === "sub" ? "proxy.d.sub" : "proxy.d.links", { n: s.count ?? 0, types: typeList(s.types) });
    return t(s.login ? "egress.d.customLogin" : "egress.d.custom", { scheme: s.scheme ?? "", host: s.host ?? "", port: s.up_port ?? 0 });
  };
  const state = (s: EgressSource): { tone: Tone; text: string } => {
    const r = rowState(s, w, v);
    if (r !== "live") return { tone: ROW_TONE[r], text: t(`proxy.row.${r}`) };
    if (s.kind === "warp") return { tone: PHASE_TONE[phase(w)], text: t(`warp.phase.${phase(w)}`) };
    const st = liveState(s);
    return { tone: TONE[st], text: t(`egress.state.${st}`) };
  };
  /** Details that are being worked in must not close by themselves when the state changes. */
  const run = (s: EgressSource, key: string, call: () => Promise<unknown>, ok = "") => {
    setOpen((o) => ({ ...o, [s.id]: true }));
    setTest(null); // the old test result may no longer hold after this action
    return act(`${key}-${s.id}`, call, ok);
  };
  /** The Select button disappears from the selected connection, so the focus moves to Details in the same row. */
  const pick = async (s: EgressSource, name: string) => {
    if (await act(`use-${s.id}`, () => moving(() => post(`/api/egress/${s.id}/use`, {}), isUsing(s.id, tunEngaged(tun))), t(v.on ? "proxy.pickedOn" : "proxy.picked", { name }))) document.getElementById(`px-t-${s.id}`)?.focus({ preventScroll: true });
  };
  const remove = (s: EgressSource) => {
    setBlockedErr("");
    if (carriesProxy(s, w, e, tun)) setBlocked(s);
    else setDel(s);
  };
  const proxyOffThenRemove = async (s: EgressSource) => {
    setBlockedErr("");
    setBlockedBusy(true);
    try {
      await turnOff(w, tun);
      await reload();
      setBlocked(null);
      setDel(s);
    } catch (err) {
      setBlockedErr(errText(err));
    } finally {
      setBlockedBusy(false);
    }
  };

  const row = (s: EgressSource) => {
    const name = sourceName(s);
    const st = liveState(s);
    const warp = s.kind === "warp";
    const ph = warp ? phase(w) : null;
    const ready = isReady(s, w);
    const chosen = s.id === v.chosen?.id;
    const old = s.kind === "old";
    const lock = !chosen && !ready && !old;
    const live = state(s);
    const shown = open[s.id] ?? needsAttention(s, w, e);
    const box = `px-d-${s.id}`;
    const connected = w.state === "connected" || w.state === "connecting";
    return (
      <li key={s.id} className="px-conn">
        <div className="px-conn-head">
          <div className="px-conn-id">
            <div className="row">
              <strong>{name}</strong>
              <Chip tone={live.tone} busy={ph === "connecting"}>{live.text}</Chip>
            </div>
            <p className="small muted">{describe(s)}</p>
            {st === "starting" && <p className="small">{t("egress.starting", { pct: s.progress ?? 0 })}</p>}
            {st === "failing" && <p className="small px-why">{sentence(t(`err.px.why_${s.why}`))}.{s.why_first && s.why_first !== s.why && ` ${t("proxy.whyFirst", { reason: t(`err.px.why_${s.why_first}`) })}`}</p>}
            {s.kind === "proxy" && st === "ready" && s.server && (s.count ?? 0) > 1 && <p className="small">{t(s.server.ms ? "proxy.via" : "proxy.viaUntested", { name: s.server.name, ms: s.server.ms ?? 0 })}</p>}
            {ready && sameIp(s) && <p className="small">{t("proxy.exposed.row")}</p>}
            {chosen && !["used", "chosen"].includes(rowState(s, w, v)) && <p className="small">{t(v.on ? "proxy.chosenOn" : "proxy.chosenOff")}</p>}
            {old && <p className="small">{t("proxy.old.why")}</p>}
          </div>
          <div className="row px-conn-act">
            {!chosen && !old && (
              <button type="button" className="btn btn-sm" aria-label={t("proxy.pickAria", { name })} aria-describedby={lock ? `px-l-${s.id}` : undefined} disabled={!!busy || !ready} onClick={() => void pick(s, name)}>
                {t("proxy.pick")}
              </button>
            )}
            {old && (
              <button type="button" className="btn btn-sm btn-danger-ghost" disabled={!!busy} aria-label={t("proxy.removeAria", { name })} onClick={() => remove(s)}>
                <Trash2 size={16} aria-hidden="true" />
                {t("proxy.remove")}
              </button>
            )}
            {!old && (
              <button data-read type="button" id={`px-t-${s.id}`} className="btn btn-sm px-toggle" aria-expanded={shown} aria-controls={shown ? box : undefined} aria-label={t("proxy.detailAria", { name })} onClick={() => setOpen((o) => ({ ...o, [s.id]: !shown }))}>
                {t("proxy.detail")}
                <ChevronDown size={16} aria-hidden="true" />
              </button>
            )}
            {lock && <p id={`px-l-${s.id}`} className="small muted px-lock">{t("proxy.pickHint")}</p>}
          </div>
        </div>
        {shown && !old && (
          <div id={box} className="px-detail stack">
            {st === "missing" && <p className="small">{t(`egress.missing.${s.kind}`)}</p>}
            <div className="row">
              {warp && ph !== "notinstalled" && ph !== "unregistered" && (
                <button type="button" className="btn btn-sm" disabled={!!busy || (!connected && ph === "unsafe")} onClick={() => void run(s, "conn", () => post(connected ? "/api/warp/disconnect" : "/api/warp/connect", {}), t(!connected ? "warp.connected" : chosen && v.on ? (w.sysproxy.strict ? "warp.disconnectedStrict" : "warp.disconnectedUsed") : "warp.disconnected"))}>
                  {connected ? <Unplug size={16} aria-hidden="true" /> : <Plug size={16} aria-hidden="true" />}
                  {busy === `conn-${s.id}` ? t("common.processing") : t(connected ? "warp.disconnect" : "warp.connect")}
                </button>
              )}
              {st === "missing" && (
                <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void run(s, "tool", () => post("/api/egress/install-tool", { kind: s.kind }), t("egress.toolInstalled"))}>
                  <Download size={16} aria-hidden="true" />
                  {busy === `tool-${s.id}` ? t("egress.installing") : t("egress.install")}
                </button>
              )}
              {!warp && st !== "missing" && (
                <button type="button" className="btn btn-sm" disabled={!!busy} onClick={() => void run(s, "run", () => post(`/api/egress/${s.id}/${s.running ? "stop" : "start"}`, {}), t(s.running ? "egress.stopped" : "egress.started", { name }))}>
                  {s.running ? <Square size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                  {busy === `run-${s.id}` ? t("common.processing") : t(s.running ? "egress.stop" : "egress.start")}
                </button>
              )}
              {!(warp && fullTunnel(w)) && <button type="button" className="btn btn-sm" disabled={!!busy || !s.alive} onClick={() => void run(s, "test", async () => setTest(await post<EgressTest>(`/api/egress/${s.id}/test`, {})))}>
                <FlaskConical size={16} aria-hidden="true" />
                {busy === `test-${s.id}` ? t("warp.ip.checking") : t("egress.test")}
              </button>}
              {!warp && (
                <button type="button" className="btn btn-sm" disabled={!!busy} aria-label={t("proxy.editAria", { name })} onClick={() => setEdit(s)}>
                  <Pencil size={16} aria-hidden="true" />
                  {t("proxy.edit")}
                </button>
              )}
              <button type="button" className="btn btn-sm btn-danger-ghost" disabled={!!busy} aria-label={t("proxy.removeAria", { name })} onClick={() => remove(s)}>
                <Trash2 size={16} aria-hidden="true" />
                {t("proxy.remove")}
              </button>
            </div>
            {test?.id === s.id && (
              <Alert tone={test.different && test.is_tor !== false ? "ok" : "warn"}>
                {t(test.different == null ? "proxy.test.unknown" : test.different ? "egress.test.diff" : "egress.test.same", { id: name, via: test.via, direct: test.direct })}
                {test.is_tor != null && ` ${t(test.is_tor ? "egress.test.isTor" : "egress.test.notTor")}`}
              </Alert>
            )}
            <SourceFacts s={s} />
            {s.kind === "proxy" && <ServerPicker s={s} covered={chosen && tunEngaged(tun)} busy={busy} reload={reload} run={(key, call, ok) => run(s, key, call, ok)} />}
            {warp && <WarpDetail w={w} busy={busy} chosen={chosen} reload={reload} onNote={setNote} onAllApps={onAllApps} onMode={(mode) => void run(s, "mode", () => post("/api/warp/mode", { mode }), t("warp.modeSet", { mode: t(`warp.modeName.${mode}`) }))} />}
          </div>
        )}
      </li>
    );
  };

  return (
    <Card title={<span className="with-icon" id="px-connections" tabIndex={-1}><Route size={18} aria-hidden="true" /> {t("egress.title")}</span>}>
      <div className="stack">
        <ActionNote note={note} />
        {e.sources.length > 0 ? <ul className="px-conns">{e.sources.map(row)}</ul> : !adding.open && <EmptyState kind="start" compact icon={Route} title={t("empty.connections.t")} desc={t("empty.connections.d")} />}
        {adding.open ? (
          <AddConnection w={w} e={e} reload={reload} onClose={(n) => { adding.hide(); setNote(n ?? null); void reload(); }} />
        ) : (
          <div className="row">
            <button type="button" ref={adding.back ? focusIn : undefined} className="btn" disabled={!!busy} onClick={() => { setNote(null); adding.show(); }}>
              <Plus size={18} aria-hidden="true" />
              {t("egress.add")}
            </button>
          </div>
        )}
      </div>

      {edit && <EditConnection s={edit} carrying={carriesProxy(edit, w, e, tun)} onClose={() => setEdit(null)} onSaved={async () => { setNote({ tone: "ok", text: t("proxy.edit.saved") }); await reload(); }} />}

      {blocked && (
        <Modal title={t("proxy.blocked.title", { name: sourceName(blocked) })} onClose={() => setBlocked(null)}>
          <div className="stack">
            <p>{t("proxy.blocked.body", { name: sourceName(blocked) })}</p>
            {blockedErr && <Alert>{blockedErr}</Alert>}
            <div className="row-end">
              <button type="button" className="btn" data-autofocus onClick={() => setBlocked(null)}>{t("common.cancel")}</button>
              <button type="button" className="btn btn-primary" disabled={blockedBusy} onClick={() => void proxyOffThenRemove(blocked)}>{t(blockedBusy ? "common.processing" : "proxy.blocked.go")}</button>
            </div>
          </div>
        </Modal>
      )}

      {del && del.kind !== "warp" && (
        <ConfirmDialog
          title={t("egress.del.title", { name: sourceName(del) })}
          body={
            <div className="stack">
              <p>{t(del.kind === "proxy" ? "proxy.del.accounts" : del.kind === "old" ? "proxy.old.del" : "egress.del.body")}</p>
              {del.id === e.active && <p>{t("proxy.del.chosen")}</p>}
            </div>
          }
          word={sourceName(del)}
          verb={t("egress.remove")}
          onClose={() => setDel(null)}
          onConfirm={async () => {
            await post(`/api/egress/${del.id}/remove`, {});
            setNote({ tone: "ok", text: t("egress.removed", { name: sourceName(del) }) });
            await reload();
          }}
        />
      )}
      {del?.kind === "warp" && (
        <ConfirmDialog
          title={t("warp.uninstall.title")}
          body={
            <div className="stack">
              <p>{t("warp.uninstall.body")}</p>
              {del.id === e.active && <p>{t("proxy.del.chosen")}</p>}
              <Field label={t("fw.install.pw")} hint={t("proxy.removePwHint")}>
                {(id, d) => <input id={id} aria-describedby={d} type="password" autoComplete="new-password" placeholder={t("fw.install.pwPh")} value={pw} onChange={(ev) => setPw(ev.target.value)} />}
              </Field>
            </div>
          }
          word="warp"
          blocked={!pw}
          verb={t("warp.uninstall")}
          onClose={() => { setDel(null); setPw(""); }}
          onConfirm={async () => {
            const secret = pw; // dropped from state as soon as it is sent; not stored in the browser
            setPw("");
            await post("/api/warp/uninstall", { password: secret });
            setNote({ tone: "ok", text: t("warp.uninstalled") });
            await reload();
          }}
        />
      )}
    </Card>
  );
}
