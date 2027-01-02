import { useT } from "./i18n";
import { ScrollRow, TabIcon } from "./tabicons";
import { Children, useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Info, LoaderCircle, RotateCw, TriangleAlert, X, type LucideIcon } from "lucide-react";
import { errText } from "./api";
import { getRole } from "./role";
import { newOrder } from "./order";
import { useRefreshable } from "./refresh";
import { EmptyState, type EmptyProps } from "./features/ui/EmptyState";
import { Field, FieldGroup, FormEnd, Send, typedAgain } from "./features/ui/form";
import { sentence } from "./lib";

export { EmptySearch, EmptyState, searchEmpty, type EmptyAction, type EmptyKind, type EmptyProps } from "./features/ui/EmptyState";
export { Field, FieldGroup, Form, FormEnd, Need, Send, inRange, typedAgain, unless, useLack, useReply } from "./features/ui/form";
export { sentence } from "./lib";

/** useLoad: loads data with a consistent loading/error/empty state. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const [order] = useState(newOrder);
  const reload = useCallback(async () => {
    const n = order.next();
    setLoading(true);
    try {
      const d = await fnRef.current();
      if (!order.take(n)) return;
      setData(d);
      setError("");
    } catch (e) {
      if (order.take(n)) setError(errText(e));
    } finally {
      if (order.last(n)) setLoading(false);
    }
  }, [order]);
  useEffect(() => {
    order.drop();
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useRefreshable(reload);
  return { data, error, loading, reload };
}

export type SkeletonKind = "rows" | "cards" | "chart";

/** Outline of the content while loading: its shape imitates the content (table rows, number cards, charts) so that the layout does not jump. Appears after a
 *  short delay, so that fast loads do not flicker. */
export function Skeleton({ kind = "rows" }: { kind?: SkeletonKind }) {
  const t = useT();
  return (
    <div className={`sk-wrap sk-${kind}`} role="status" aria-busy="true">
      <span className="sr">{t("state.loading")}</span>
      {kind === "rows" && [0, 1, 2, 3, 4].map((i) => (
        <div className="sk-row" key={i} aria-hidden="true">
          <span className="sk sk-dot" />
          <span className="sk sk-line" style={{ width: `${44 + ((i * 17) % 30)}%` }} />
          <span className="sk sk-chip" />
        </div>
      ))}
      {kind === "cards" && [0, 1, 2, 3].map((i) => (
        <div className="sk-card" key={i} aria-hidden="true">
          <span className="sk sk-line" style={{ width: "40%" }} />
          <span className="sk sk-big" />
          <span className="sk sk-line" style={{ width: "70%" }} />
        </div>
      ))}
      {kind === "chart" && (
        <div className="sk-chart" aria-hidden="true">
          <span className="sk sk-line" style={{ width: "30%" }} />
          <span className="sk sk-plot" />
        </div>
      )}
    </div>
  );
}

// Server message for sites whose folder is outside ~/MacPanel/wwwroot: not an error, that feature is simply not available through the panel.
export const OUTSIDE_ROOT = /di bawah ~\/MacPanel\/wwwroot/;

export function OutsideNotice() {
  const t = useT();
  return (
    <div className="state" role="status">
      <Info className="icon" size={18} aria-hidden="true" />
      <div>
        <p className="state-title">{t("state.outside.title")}</p>
        <p className="small muted">{t("state.outside.body")}</p>
      </div>
    </div>
  );
}

/** Load error: one line with a retry button. `stale`: the last data is still shown below it. */
function LoadError({ error, onRetry, stale }: { error: string; onRetry?: () => void; stale?: boolean }) {
  const t = useT();
  return (
    <div className="state state-bad state-row" role="alert">
      <span className="state-ic" aria-hidden="true">
        <TriangleAlert size={18} />
      </span>
      <div className="state-main">
        <p className="state-title">{t(stale ? "state.stale" : "state.failed")}</p>
        <p className="small muted pre">{sentence(error)}{stale ? `\n${t("state.staleBody")}` : ""}</p>
      </div>
      {onRetry && (
        <button data-read className="btn state-act" onClick={onRetry}>
          <RotateCw className="icon" size={16} aria-hidden="true" />
          {t("state.retry")}
        </button>
      )}
    </div>
  );
}

/**
 * Loading / error / empty / content. Empty: pass `emptyState` (kind, title, description, action; see EmptyState).
 * The old `emptyText` is still accepted for compatibility, but panel code uses `emptyState` (guarded by empty.guard.test.ts).
 * `stale`: earlier data is there (`stale={!!q.data}`). A failed reload then does not remove the content: the error is shown above it.
 */
export function State({ loading, error, empty, emptyText, emptyState, onRetry, skeleton, stale, children }: { loading: boolean; error: string; empty?: boolean; emptyText?: string; emptyState?: EmptyProps; onRetry?: () => void; skeleton?: SkeletonKind; stale?: boolean; children: ReactNode }) {
  const t = useT();
  if (error && OUTSIDE_ROOT.test(error)) return <OutsideNotice />;
  if (error && !stale) return <LoadError error={error} onRetry={onRetry} />;
  if (loading) return <Skeleton kind={skeleton} />;
  // The structure is the same with and without an error, so that the content (forms, dialogs) is not remounted when an error appears or disappears.
  return (
    <>
      {error && <LoadError error={error} onRetry={onRetry} stale />}
      {empty ? <EmptyState {...(emptyState ?? { kind: "start", title: emptyText ?? t("state.nodata"), compact: true })} /> : children}
    </>
  );
}

export type Tone = "ok" | "warn" | "bad" | "info" | "mute";

/** Status shapes: circle = on, square = off, ring = not active yet, triangle = warning. Always together with text. */
export function Mark({ tone }: { tone: Tone }) {
  return (
    <svg className={`mark mark-${tone === "mute" ? "off" : tone}`} width="10" height="10" viewBox="0 0 10 10" aria-hidden="true" focusable="false">
      {(tone === "ok" || tone === "info") && <circle cx="5" cy="5" r="4.2" fill="currentColor" />}
      {tone === "bad" && <rect x="1" y="1" width="8" height="8" fill="currentColor" />}
      {tone === "mute" && <circle cx="5" cy="5" r="3.7" fill="none" stroke="currentColor" strokeWidth="1.4" />}
      {tone === "warn" && <path d="M5 .8 9.4 9H.6z" fill="currentColor" />}
    </svg>
  );
}

/** Label for a type without a state ("SSD", "External", "System", "APFS"). Chip is used only for status: the ring in a "mute" Chip means not active yet. */
export function Tag({ children }: { children: ReactNode }) {
  return <span className="fs-tag">{children}</span>;
}

/** Up to this many characters a chip stays on one line, also where a longer one may wrap (touch screens, narrow tables). */
const CHIP_SHORT = 20;

export function Chip({ tone = "mute", children, busy }: { tone?: Tone; children: ReactNode; busy?: boolean }) {
  const parts = Children.toArray(children);
  const short = parts.every((x) => typeof x === "string" || typeof x === "number") && parts.join("").length <= CHIP_SHORT;
  return (
    <span className={`chip chip-${tone}${short ? " chip-short" : ""}`}>
      {busy ? <LoaderCircle className="icon spin" size={12} aria-hidden="true" /> : <Mark tone={tone} />}
      {children}
    </span>
  );
}

/** Loads data periodically (e.g. service status). Stops while the tab is hidden. */
export function usePoll<T>(fn: () => Promise<T>, everyMs: number, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const [order] = useState(newOrder);
  const reload = useCallback(async () => {
    const n = order.next();
    try {
      const d = await fnRef.current();
      if (!order.take(n)) return;
      setData(d);
      setError("");
    } catch (e) {
      if (!order.take(n)) return;
      setError(errText(e));
    }
    setLoading(false);
  }, [order]);
  useEffect(() => {
    order.drop();
    setLoading(true);
    void reload();
    const t = setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, everyMs);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [everyMs, ...deps]);
  useRefreshable(reload);
  return { data, error, loading, reload };
}

export function statusTone(s: string): Tone {
  if (["ok", "jalan", "terpasang", "aktif", "running"].includes(s)) return "ok";
  if (["gagal", "timeout", "terputus", "error"].includes(s)) return "bad";
  if (["terjadwal", "antre"].includes(s)) return "info";
  if (["berjalan", "tidak dimuat", "sebagian"].includes(s)) return "warn";
  return "mute";
}

/** Card. `icon` gives the title the standard form of the System page: an 18 px icon in the text color to the left of the title. */
export function Card({ title, icon: Icon, action, children, className = "" }: { title?: ReactNode; icon?: LucideIcon; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && (
        <header className="card-head">
          {title && <h2 className="card-title">{Icon ? <span className="with-icon"><Icon size={18} aria-hidden="true" /> {title}</span> : title}</h2>}
          {action}
        </header>
      )}
      {children}
    </section>
  );
}

export function PageHead({ title, desc, action }: { title: string; desc?: string; action?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {desc && <p className="muted">{desc}</p>}
      </div>
      {action && <div className="page-actions">{action}</div>}
    </div>
  );
}

/** The open dialogs, the top one last: only that one responds to Esc and Tab (e.g. the step-up password on top of a confirmation). */
const openModals: HTMLElement[] = [];

/** Dialog: the focus goes in and stays locked inside, Escape closes, the focus returns to the trigger. */
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const tid = useId();
  // onClose is often a new function on every parent render; through a ref, so that the effect (initial focus + focus restore) only runs once per opening.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  /** The last control that had the focus inside the dialog. */
  const last = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const node = ref.current!;
    openModals.push(node);
    const top = () => openModals[openModals.length - 1] === node;
    const focusable = () => Array.from(node.querySelectorAll<HTMLElement>('button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex]:not([tabindex="-1"])')).filter((el) => el.checkVisibility?.() ?? true);
    (node.querySelector<HTMLElement>("[data-autofocus]") ?? focusable()[0] ?? node).focus();
    // Attached to document, not to the dialog: a button disabled while processing drops the focus to <body>, and from then on the dialog receives no keys.
    const onKey = (e: KeyboardEvent) => {
      if (!top()) return;
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current();
      } else if (e.key === "Tab") {
        const f = focusable();
        const at = document.activeElement;
        if (at && at !== node && node.contains(at) && at !== (e.shiftKey ? f[0] : f[f.length - 1])) return; // mid-dialog: the browser's default order
        e.preventDefault();
        ((e.shiftKey ? f[f.length - 1] : f[0]) ?? node).focus();
      }
    };
    // Last safety net (e.g. a radio group, which has only one Tab stop): focus that escapes behind the dialog is pulled back.
    const onFocus = (e: FocusEvent) => {
      if (node.contains(e.target as Node)) last.current = e.target as HTMLElement;
      else if (top()) (focusable()[0] ?? node).focus();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("focusin", onFocus);
    last.current = document.activeElement as HTMLElement | null;
    document.body.classList.add("modal-open");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("focusin", onFocus);
      openModals.splice(openModals.indexOf(node), 1);
      if (!openModals.length) document.body.classList.remove("modal-open");
      // The trigger may be gone (a row just deleted) or disabled (its action still runs): the focus goes to the page content, not to the start of the document.
      if (prev?.isConnected) prev.focus?.();
      if (document.activeElement !== prev) document.getElementById("main")?.focus({ preventScroll: true });
    };
  }, []);
  // Where a scrollbar takes room (a Mac with a mouse), this one lies in the right margin. Taken from the text instead, lines would wrap when it appears and the fields would move.
  useLayoutEffect(() => {
    const el = body.current!;
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => fit());
    const fit = () => {
      const bar = el.offsetWidth - el.clientWidth;
      if (!bar) return;
      el.style.setProperty("--bar", `${bar}px`);
      el.style.overflowY = "scroll"; // from now on, also when everything fits: a dialog that only just fits would go back and forth
      ro?.disconnect();
    };
    ro?.observe(el);
    fit();
    return () => ro?.disconnect();
  }, []);
  // The button that was disabled is active again (the action failed): return the focus to it so that it can be repeated right away.
  useEffect(() => {
    if (document.activeElement === document.body && last.current?.tagName === "BUTTON" && last.current.isConnected) last.current.focus();
  });
  return (
    <div
      className="scrim"
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget) return;
        e.preventDefault(); // without this the browser moves the focus to <body> after it was returned to the trigger
        onClose();
      }}
    >
      <div ref={ref} className={`modal ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={tid} tabIndex={-1}>
        <header className="modal-head">
          <h2 id={tid}>{title}</h2>
          <button data-read className="btn btn-ghost btn-icon" onClick={onClose} aria-label={t("modal.close")}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div ref={body} className="modal-body">{children}</div>
      </div>
    </div>
  );
}

/** Confirmation of a destructive action: the user retypes a keyword. api() asks for the step-up password automatically. */
/** `blocked` = why the confirm button stays disabled even if the word has been typed: a condition in `body` is not met yet (e.g. the plan is not shown yet). */
export function ConfirmDialog({ title, body, word, verb, blocked, told, onConfirm, onClose }: { title: string; body: ReactNode; word: string; verb: string; blocked?: string; /** true when a field in the body says what went wrong */ told?: (e: unknown) => boolean; onConfirm: () => Promise<void>; onClose: () => void }) {
  const t = useT();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const readOnly = getRole() === "viewer"; // the server refuses every action behind this dialog, so say so before anything is typed
  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      await onConfirm();
      onClose();
    } catch (e) {
      if (!told?.(e)) setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose}>
      <FieldGroup>
      <div className="stack">
        <div>{body}</div>
        {readOnly ? (
          <Alert tone="warn">{t("confirm.readOnly")}</Alert>
        ) : (
          <Field label={t("confirm.type", { word })} {...typedAgain(typed, word)}>
            {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} data-autofocus className="mono" placeholder={word} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />}
          </Field>
        )}
        {err && (
          <p className="alert alert-bad pre" role="alert">
            {err}
          </p>
        )}
        {readOnly ? (
          <div className="row-end"><button data-read className="btn" onClick={onClose}>{t("common.close")}</button></div>
        ) : (
          <FormEnd why={blocked}>
            <button data-read className="btn" onClick={onClose}>{t("common.cancel")}</button>
            <Send tone="danger" busy={busy} onClick={submit}>{busy ? t("common.processing") : verb}</Send>
          </FormEnd>
        )}
      </div>
      </FieldGroup>
    </Modal>
  );
}

export function Alert({ tone = "bad", children }: { tone?: "bad" | "ok" | "warn"; children: ReactNode }) {
  return (
    <p className={`alert alert-${tone} pre`} role={tone === "bad" ? "alert" : "status"}>
      {children}
    </p>
  );
}

/** A row of tabs. The content must be wrapped in <TabPanel id={active tab}> so that aria-controls points to an existing element. */
export function Tabs({ tabs, value, onChange, label }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void; label: string }) {
  const onKey = (e: React.KeyboardEvent, i: number) => {
    let n = i;
    if (e.key === "ArrowRight") n = (i + 1) % tabs.length;
    else if (e.key === "ArrowLeft") n = (i - 1 + tabs.length) % tabs.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = tabs.length - 1;
    else return;
    e.preventDefault();
    onChange(tabs[n].id);
    document.getElementById(`tab-${tabs[n].id}`)?.focus();
  };
  const t0 = useT();
  return (
    <ScrollRow className="tabs" role="tablist" aria-label={label} activeKey={value} prevLabel={t0("common.scrollPrev")} nextLabel={t0("common.scrollNext")}>
      {tabs.map((t, i) => (
        <button key={t.id} id={`tab-${t.id}`} role="tab" aria-selected={value === t.id} aria-controls={value === t.id ? `panel-${t.id}` : undefined} tabIndex={value === t.id ? 0 : -1} className={`tab ${value === t.id ? "on" : ""}`} onClick={() => onChange(t.id)} onKeyDown={(e) => onKey(e, i)}>
          <TabIcon id={t.id} />
          {t.label}
        </button>
      ))}
    </ScrollRow>
  );
}

/** Content of the tab chosen in <Tabs>. */
export function TabPanel({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} className="tabpanel">
      {children}
    </div>
  );
}
