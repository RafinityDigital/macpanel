import { useT } from "./i18n";
import { ScrollRow, TabIcon } from "./tabicons";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Info, LoaderCircle, RotateCw, TriangleAlert, X, type LucideIcon } from "lucide-react";
import { errText } from "./api";
import { getRole } from "./role";
import { newOrder } from "./order";
import { useRefreshable } from "./refresh";
import { EmptyState, type EmptyProps } from "./features/ui/EmptyState";

export { EmptySearch, EmptyState, searchEmpty, type EmptyAction, type EmptyKind, type EmptyProps } from "./features/ui/EmptyState";

/** useLoad: muat data dengan status memuat/galat/kosong yang konsisten (R-27). */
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

/** Kerangka isi saat memuat: bentuknya meniru isi (baris tabel, kartu angka, grafik) supaya tata letak tidak melompat. Muncul setelah jeda singkat agar muatan cepat tidak berkedip. */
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

// Pesan server untuk situs yang foldernya di luar ~/MacPanel/wwwroot: bukan galat, fitur itu memang tidak tersedia lewat panel.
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

/** Pesan galat server sering huruf kecil semua ("gagal membaca ..."); tampilkan sebagai kalimat. */
export const sentence = (m: string) => (m ? m.charAt(0).toUpperCase() + m.slice(1) : m);

/** Galat memuat: satu baris dengan tombol coba lagi. `stale`: data terakhir masih tampil di bawahnya. */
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
        <button className="btn state-act" onClick={onRetry}>
          <RotateCw className="icon" size={16} aria-hidden="true" />
          {t("state.retry")}
        </button>
      )}
    </div>
  );
}

/**
 * Memuat / galat / kosong / isi. Kosong: beri `emptyState` (jenis, judul, keterangan, aksi; lihat EmptyState).
 * `emptyText` lama tetap diterima demi kompatibilitas, tetapi kode panel memakai `emptyState` (dijaga empty.guard.test.ts).
 * `stale`: data sebelumnya sudah ada (`stale={!!q.data}`). Muat ulang yang gagal lalu tidak menghapus isi: galat tampil di atasnya.
 */
export function State({ loading, error, empty, emptyText, emptyState, onRetry, skeleton, stale, children }: { loading: boolean; error: string; empty?: boolean; emptyText?: string; emptyState?: EmptyProps; onRetry?: () => void; skeleton?: SkeletonKind; stale?: boolean; children: ReactNode }) {
  const t = useT();
  if (error && OUTSIDE_ROOT.test(error)) return <OutsideNotice />;
  if (error && !stale) return <LoadError error={error} onRetry={onRetry} />;
  if (loading) return <Skeleton kind={skeleton} />;
  // Susunannya sama dengan dan tanpa galat, supaya isi (formulir, dialog) tidak dipasang ulang saat galat muncul atau hilang.
  return (
    <>
      {error && <LoadError error={error} onRetry={onRetry} stale />}
      {empty ? <EmptyState {...(emptyState ?? { kind: "start", title: emptyText ?? t("state.nodata"), compact: true })} /> : children}
    </>
  );
}

export type Tone = "ok" | "warn" | "bad" | "info" | "mute";

/** Bentuk status: lingkaran = hidup, kotak = mati, cincin = belum aktif, segitiga = peringatan. Selalu bersama teks. */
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

/** Label jenis tanpa keadaan ("SSD", "Eksternal", "Sistem", "APFS"). Chip dipakai hanya untuk status: cincin di Chip "mute" berarti belum aktif. */
export function Tag({ children }: { children: ReactNode }) {
  return <span className="fs-tag">{children}</span>;
}

export function Chip({ tone = "mute", children, busy }: { tone?: Tone; children: ReactNode; busy?: boolean }) {
  return (
    <span className={`chip chip-${tone}`}>
      {busy ? <LoaderCircle className="icon spin" size={12} aria-hidden="true" /> : <Mark tone={tone} />}
      {children}
    </span>
  );
}

/** Muat data berkala (mis. status layanan). Berhenti saat tab tersembunyi. */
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

/** Kartu. `icon` memberi judul bentuk baku halaman Sistem: ikon 18 px sewarna teks di kiri judul. */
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

export function Field({ label, hint, children }: { label: string; hint?: string; children: (id: string, describedBy?: string) => ReactNode }) {
  const id = useId();
  const hid = hint ? `${id}-h` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children(id, hid)}
      {hint && (
        <p id={hid} className="small muted">
          {hint}
        </p>
      )}
    </div>
  );
}

/** Dialog yang sedang terbuka, yang teratas di akhir: hanya dia yang menjawab Esc dan Tab (mis. kata sandi ulang di atas konfirmasi). */
const openModals: HTMLElement[] = [];

/** Dialog: fokus masuk dan terkunci di dalam, Escape menutup, fokus kembali ke pemicu. */
export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const t = useT();
  const ref = useRef<HTMLDivElement>(null);
  const tid = useId();
  // onClose sering berupa fungsi baru tiap render induk; lewat ref supaya efek (fokus awal + pemulihan fokus) hanya berjalan sekali per buka.
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  /** Kontrol terakhir yang berfokus di dalam dialog. */
  const last = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const node = ref.current!;
    openModals.push(node);
    const top = () => openModals[openModals.length - 1] === node;
    const focusable = () => Array.from(node.querySelectorAll<HTMLElement>('button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex]:not([tabindex="-1"])')).filter((el) => el.checkVisibility?.() ?? true);
    (node.querySelector<HTMLElement>("[data-autofocus]") ?? focusable()[0] ?? node).focus();
    // Dipasang di document, bukan di dialog: tombol yang dimatikan saat memproses membuang fokus ke <body>, dan sejak itu dialog tidak menerima tombol apa pun.
    const onKey = (e: KeyboardEvent) => {
      if (!top()) return;
      if (e.key === "Escape") {
        e.stopPropagation();
        closeRef.current();
      } else if (e.key === "Tab") {
        const f = focusable();
        const at = document.activeElement;
        if (at && at !== node && node.contains(at) && at !== (e.shiftKey ? f[0] : f[f.length - 1])) return; // di tengah dialog: urutan bawaan browser
        e.preventDefault();
        ((e.shiftKey ? f[f.length - 1] : f[0]) ?? node).focus();
      }
    };
    // Jaring terakhir (mis. kelompok radio, yang hanya punya satu perhentian Tab): fokus yang lolos ke belakang dialog ditarik kembali.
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
      // Pemicunya bisa ikut terhapus (baris yang baru dihapus) atau sedang dimatikan (aksinya masih berjalan): fokus ke isi halaman, bukan ke awal dokumen.
      if (prev?.isConnected) prev.focus?.();
      if (document.activeElement !== prev) document.getElementById("main")?.focus({ preventScroll: true });
    };
  }, []);
  // Tombol yang tadi dimatikan sudah hidup lagi (aksi gagal): kembalikan fokus ke sana supaya bisa langsung diulang.
  useEffect(() => {
    if (document.activeElement === document.body && last.current?.tagName === "BUTTON" && last.current.isConnected) last.current.focus();
  });
  return (
    <div
      className="scrim"
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget) return;
        e.preventDefault(); // tanpa ini browser memindahkan fokus ke <body> sesudah fokus dikembalikan ke pemicunya
        onClose();
      }}
    >
      <div ref={ref} className={`modal ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={tid} tabIndex={-1}>
        <header className="modal-head">
          <h2 id={tid}>{title}</h2>
          <button className="btn btn-ghost btn-icon" onClick={onClose} aria-label={t("modal.close")}>
            <X size={18} aria-hidden="true" />
          </button>
        </header>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

/** Konfirmasi aksi merusak: pengguna mengetik ulang kata kunci. Kata sandi ulang diminta otomatis oleh api(). */
/** `blocked` = syarat di `body` belum terpenuhi (mis. rencana belum tampil), tombol konfirmasi tetap mati walau katanya sudah diketik. */
export function ConfirmDialog({ title, body, word, verb, blocked, onConfirm, onClose }: { title: string; body: ReactNode; word: string; verb: string; blocked?: boolean; onConfirm: () => Promise<void>; onClose: () => void }) {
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
      setErr(errText(e));
      setBusy(false);
    }
  };
  return (
    <Modal title={title} onClose={onClose}>
      <div className="stack">
        <div>{body}</div>
        {readOnly ? (
          <Alert tone="warn">{t("confirm.readOnly")}</Alert>
        ) : (
          <Field label={t("confirm.type", { word })}>
            {(id) => <input id={id} data-autofocus className="mono" placeholder={word} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />}
          </Field>
        )}
        {err && (
          <p className="alert alert-bad pre" role="alert">
            {err}
          </p>
        )}
        <div className="row-end">
          <button className="btn" onClick={onClose}>
            {readOnly ? t("common.close") : t("common.cancel")}
          </button>
          {!readOnly && (
            <button className="btn btn-danger" disabled={typed !== word || busy || !!blocked} onClick={submit}>
              {busy ? t("common.processing") : verb}
            </button>
          )}
        </div>
      </div>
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

/** Deret tab. Isinya wajib dibungkus <TabPanel id={tab aktif}> supaya aria-controls menunjuk elemen yang ada. */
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

/** Isi tab yang sedang dipilih di <Tabs>. */
export function TabPanel({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} className="tabpanel">
      {children}
    </div>
  );
}
