import type { ReactNode } from "react";
import { CircleCheck, CirclePlus, PlugZap, SearchX, type LucideIcon } from "lucide-react";
import { useT } from "../../i18n";

// Ikon bawaan per jenis: centang = beres, plus = belum ada isi (sebaiknya diganti ikon fitur), kaca pembesar silang = tidak ada hasil, steker = tidak tersedia.

/**
 * Empat jenis keadaan kosong:
 * - ok: semua beres (tidak ada pembaruan, tidak ada peringatan). Kabar baik, bukan kekosongan.
 * - start: belum ada isi. Jelaskan fungsi fitur dan arahkan ke aksi yang SUDAH ada di halaman.
 * - search: pencarian/saringan tidak menemukan apa pun. Selalu dengan tombol yang benar-benar mengosongkan kueri/saringan.
 * - off: fitur tidak tersedia (layanan mati, disk dicabut, belum disiapkan). Sebutkan alasan dan langkahnya.
 */
export type EmptyKind = "ok" | "start" | "search" | "off";

export interface EmptyAction {
  label: string;
  onClick?: () => void;
  /** Tautan internal (#/halaman) atau eksternal; dipakai bila tidak ada onClick. */
  href?: string;
  icon?: LucideIcon;
  disabled?: boolean;
  /** Paksa gaya tombol utama (bawaan: utama hanya pada jenis "start"). */
  primary?: boolean;
}

export interface EmptyProps {
  kind: EmptyKind;
  title: string;
  desc?: ReactNode;
  icon?: LucideIcon;
  action?: EmptyAction | null;
  /** Aksi kedua (mis. tautan panduan) di samping aksi utama. */
  secondary?: EmptyAction | null;
  /** Versi ringkas untuk kartu kecil/sub-bagian: ikon kecil, rata kiri, satu baris bila muat. */
  compact?: boolean;
}

const ICON: Record<EmptyKind, LucideIcon> = { ok: CircleCheck, start: CirclePlus, search: SearchX, off: PlugZap };

function ActionButton({ a, primary }: { a: EmptyAction; primary: boolean }) {
  const Icon = a.icon;
  const cls = primary ? "btn btn-primary" : "btn";
  const inner = (
    <>
      {Icon && <Icon size={16} aria-hidden="true" />}
      {a.label}
    </>
  );
  if (!a.onClick && a.href) {
    const ext = /^https?:/.test(a.href);
    return (
      <a className={cls} href={a.href} {...(ext ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
        {inner}
      </a>
    );
  }
  return (
    <button type="button" className={cls} onClick={a.onClick} disabled={a.disabled}>
      {inner}
    </button>
  );
}

/** Keadaan kosong yang menjelaskan: ikon, judul singkat, satu kalimat, dan aksi bila ada. Judul berupa teks biasa (bukan heading) agar urutan heading halaman tidak rusak. */
export function EmptyState({ kind, title, desc, icon, action, secondary, compact }: EmptyProps) {
  const Icon = icon ?? ICON[kind];
  // Aksi utama di "start" ditonjolkan; di jenis lain aksi bersifat pemulihan (periksa lagi, hapus pencarian) sehingga tombol biasa.
  const primary = kind === "start";
  const live = kind === "ok" || kind === "search";
  return (
    <div className={`es es-${kind}${compact ? " es-compact" : ""}`} data-empty={kind} {...(live ? { role: "status" } : {})}>
      <span className="es-ic" aria-hidden="true">
        <Icon size={compact ? 18 : 24} />
      </span>
      <div className="es-main">
        <p className="es-title">{title}</p>
        {desc && <p className="es-desc">{desc}</p>}
      </div>
      {(action || secondary) && (
        <div className="row es-act">
          {action && <ActionButton a={action} primary={action.primary ?? primary} />}
          {secondary && <ActionButton a={secondary} primary={false} />}
        </div>
      )}
    </div>
  );
}

/** Props EmptyState untuk "tidak ada hasil"; dipakai EmptySearch dan State (emptyState). `q` kosong berarti hanya saringan yang aktif. */
export function searchEmpty(t: (k: string, v?: Record<string, string | number>) => string, q: string, onClear: () => void, what?: string): EmptyProps {
  const query = q.trim();
  return {
    kind: "search",
    title: query ? t("empty.search.title", { q: query }) : t("empty.filter.title"),
    desc: what ?? (query ? t("empty.search.desc") : t("empty.filter.desc")),
    action: { label: query ? t("empty.search.clear") : t("empty.filter.reset"), onClick: onClear },
  };
}

/**
 * Tidak ada hasil pencarian/saringan.
 * onClear WAJIB benar-benar mengosongkan kueri dan saringan (useListView.clear melakukannya).
 */
export function EmptySearch({ q, onClear, compact, what }: { q: string; onClear: () => void; compact?: boolean; what?: string }) {
  const t = useT();
  return <EmptyState {...searchEmpty(t, q, onClear, what)} compact={compact} />;
}
