import { useCallback, useEffect, useState, type HTMLAttributes, type ReactNode } from "react";
import { BellRing, Info, Ban, Bot, User, ShieldAlert, CalendarCheck, Feather, Activity, AppWindow, Archive, ArrowRightLeft, Boxes, Box, Calendar, Circle, CircleStop, Clock, Cog, Container, Cpu, Database, DatabaseBackup, Eraser, FileCode, FileText, GitBranch, Globe, HardDrive, KeyRound, Layers, LayoutGrid, Lock, LogIn, LogOut, MemoryStick, Network, Package, PanelTop, Pause, Play, Power, RefreshCw, ScrollText, ShieldCheck, SlidersHorizontal, Store, Trash2, TriangleAlert, Wrench, Zap, Terminal, Route, Settings, Gauge, Rocket, Waypoints, CalendarClock, Radio, Code, ListChecks, ListTodo, Film, PackageCheck, Hourglass, CircleCheck, History, Siren, UserCog, type LucideIcon, ChevronLeft, ChevronRight } from "lucide-react";

// Decorative icons for tabs and filters, mapped from the id so that a new tab gets one automatically, without changing every list. Each icon was chosen because
// it fits the content (aria-hidden: the text label is still there). Unknown id: a neutral dot, not a random icon.
const MAP: Record<string, LucideIcon> = {
  // general filters
  all: LayoutGrid, php: FileCode, proxy: ArrowRightLeft, statis: FileText, apache: Feather, kustom: SlidersHorizontal, sistem: ShieldCheck, jeda: Pause,
  "Web server": Globe, PHP: FileCode, Database: Database, "Cache dan antrean": Layers, Monitoring: Activity, Jaringan: Network, "Alat pengembangan": Wrench, Sistem: ShieldCheck,
  _bermasalah: TriangleAlert, _opsional: Power,
  mariadb: Database, mysql: Database, pgsql: Database, redis: Zap, "slow-mariadb": Database, "slow-mysql": Database, "slow-pgsql": Database,
  baru: Clock, bulan: Calendar, lama: Archive,
  running: Play, stopped: CircleStop,
  login: LogIn, fail: TriangleAlert, backup: DatabaseBackup, clean: Eraser, token: KeyRound, gagal: TriangleAlert, berjalan: RefreshCw, timeout: Clock,
  ok: CircleCheck, locked: Lock, logout: LogOut,
  // page tabs
  umum: Settings, domain: Globe, akses: Lock, env: KeyRound, trafik: Gauge, deploy: Rocket, cabang: GitBranch, salinan: GitBranch, rewrite: Route, ssl: ShieldCheck, publik: Radio, halaman: PanelTop, config: FileCode, log: ScrollText, antrean: ListTodo,
  ext: Package, ini: SlidersHorizontal, fpm: Terminal,
  apps: Store, container: Box, compose: Layers, image: Package,
  worker: Cog, job: CalendarClock,
  status: CircleCheck, isi: SlidersHorizontal, bersihkan: Eraser, repo: GitBranch,
  human: User, bot: Bot, failed: TriangleAlert, ip: Network, ua: AppWindow, path: FileText, country: Globe,
  ringkas: Activity, blokir: Ban, riwayat: History, situs: Globe, darurat: Siren, aturan: SlidersHorizontal,
  akun: User, peran: UserCog,
  versi: RefreshCw, celah: ShieldAlert, dukungan: CalendarCheck, macpanel: History,
  antre: Hourglass, selesai: CircleCheck, installed: PackageCheck, monitoring: Activity, database: Database, developer: Code, productivity: ListChecks, network: Network, storage: HardDrive, media: Film, other: Package,
  newver: Rocket, runtime: Boxes, app: AppWindow, tool: Wrench, lib: Layers, panel: ShieldCheck, outdated: RefreshCw, pinned: Lock, direct: Package, removable: Trash2, terpasang: PackageCheck,
  notifikasi: BellRing, tentang: Info, keamanan: ShieldCheck, proses: Cpu, disk: HardDrive, memori: MemoryStick, dns: Network, tailscale: Waypoints, docker: Container,
};

export function TabIcon({ id }: { id: string }) {
  const I = MAP[id] ?? Circle;
  return <I size={id in MAP ? 16 : 8} className="tab-ic" aria-hidden="true" />;
}

/** A row that scrolls sideways (instead of wrapping): a fade on the edge that still has content, a vertical mouse wheel scrolls the row when it can, and the
 *  active tab comes into view on its own. */
export function useScrollRow(activeKey: string) {
  // The element is kept in state: the row may only be rendered after the data has loaded, and the effect must run again at that point.
  const [el, ref] = useState<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!el) return;
    const mark = () => {
      el.dataset.left = el.scrollLeft > 2 ? "1" : "0";
      el.dataset.right = el.scrollLeft + el.clientWidth < el.scrollWidth - 2 ? "1" : "0";
    };
    const wheel = (e: WheelEvent) => {
      if (e.deltaX !== 0 || el.scrollWidth <= el.clientWidth) return;
      const max = el.scrollWidth - el.clientWidth;
      if ((e.deltaY < 0 && el.scrollLeft <= 0) || (e.deltaY > 0 && el.scrollLeft >= max)) return; // at the end: let the page scroll
      e.preventDefault();
      el.scrollLeft += e.deltaY;
    };
    mark();
    el.addEventListener("scroll", mark, { passive: true });
    el.addEventListener("wheel", wheel, { passive: false });
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(mark) : null;
    ro?.observe(el);
    return () => {
      el.removeEventListener("scroll", mark);
      el.removeEventListener("wheel", wheel);
      ro?.disconnect();
    };
  }, [el]);
  useEffect(() => {
    const on = el?.querySelector<HTMLElement>(".on");
    if (!on || !el) return;
    const r = el;
    const a = on.getBoundingClientRect();
    const b = r.getBoundingClientRect();
    if (a.left < b.left + 24) r.scrollLeft -= b.left + 24 - a.left;
    else if (a.right > b.right - 24) r.scrollLeft += a.right - (b.right - 24);
  }, [el, activeKey]);
  return ref;
}

/** A scrollable row + left/right arrows for the mouse (shown only on an edge that still has content; touch screens use swiping and the fade). */
export function ScrollRow({ activeKey, className, children, prevLabel, nextLabel, ...rest }: { activeKey: string; className: string; children: ReactNode; prevLabel: string; nextLabel: string } & HTMLAttributes<HTMLDivElement>) {
  const ref = useScrollRow(activeKey);
  const [el, setEl] = useState<HTMLDivElement | null>(null);
  const setRef = useCallback((n: HTMLDivElement | null) => { setEl(n); ref(n); }, [ref]);
  const go = (dir: -1 | 1) => el?.scrollBy({ left: dir * Math.max(160, el.clientWidth * 0.6), behavior: "smooth" });
  return (
    <div className="scroll-wrap">
      <div {...rest} className={className} ref={setRef}>{children}</div>
      <button data-read type="button" className="scroll-arrow scroll-prev" tabIndex={-1} aria-label={prevLabel} onClick={() => go(-1)}><ChevronLeft size={18} aria-hidden="true" /></button>
      <button data-read type="button" className="scroll-arrow scroll-next" tabIndex={-1} aria-label={nextLabel} onClick={() => go(1)}><ChevronRight size={18} aria-hidden="true" /></button>
    </div>
  );
}
