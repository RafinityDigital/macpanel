import { t } from "../../i18n";
import { uninstallLang } from "../uninstall/model";

// Tab Tailscale: panel hanya membaca status dan menampilkan perintah; yang mengubah dijalankan pemilik di Terminal.
export interface Tailnet {
  state: string;
  self_online: boolean;
  peers: number;
  peers_online: number;
  health: string[];
  ip: string | null;
  name: string | null;
  version: string | null;
}
export interface TsDevice {
  name: string;
  dns: string;
  os: string;
  ips: string[];
  online: boolean;
  self: boolean;
}
export interface TsInfo {
  formula: boolean;
  /** Tailscale.app terpasang. Server lama tidak mengirimnya: lihat viaApp. */
  app?: boolean;
  daemon_plist: boolean;
  tailnet: Tailnet | null;
  error: string | null;
  devices?: TsDevice[];
  /** Benar bila daftar perangkat tidak terbaca (bukan berarti tidak ada perangkat). */
  devices_failed?: boolean;
}

export type Phase = "missing" | "running" | "stopped" | "login" | "unknown";

/** Tailscale dari Tailscale.app, bukan paket Homebrew: `lab tailscale` menolak mengaturnya, jadi perintahnya tidak boleh disarankan. */
export const viaApp = (i: TsInfo): boolean => !i.formula && (i.app ?? !!i.tailnet);

export function phase(i: TsInfo): Phase {
  const s = i.tailnet?.state;
  if (!i.formula && !s && !viaApp(i)) return "missing";
  if (s === "Running") return "running";
  if (s === "NeedsLogin" || s === "NeedsMachineAuth") return "login";
  if (s === "Stopped" || s === "Starting" || s === "NoState") return "stopped";
  return "unknown";
}

/** Nama pendek perangkat: label pertama nama MagicDNS. */
export const shortName = (n: string | null | undefined) => (n ?? "").split(".")[0];

/** Yang online dulu, Mac ini paling atas, lalu menurut nama. */
export function sortDevices(l: readonly TsDevice[]): TsDevice[] {
  return [...l].sort((a, b) => Number(b.online) - Number(a.online) || Number(b.self) - Number(a.self) || a.name.localeCompare(b.name));
}

export const osName = (os: string) => (os === "linux" ? "Linux" : os === "windows" ? "Windows" : os === "android" ? "Android" : os);

export type ActionId = "install" | "login" | "start" | "restart" | "down" | "stop" | "uninstall";

export interface Action {
  id: ActionId;
  title: string;
  why: string;
  plan?: string; // tanpa --apply: hanya rencana
  run: string;
  danger: boolean; // memutus akses jarak jauh
}

const act = (id: ActionId, run: string, danger: boolean, plan?: string): Action => ({
  id,
  run,
  danger,
  plan,
  get title() { return t(`system.ts.a.${id}`); },
  get why() { return t(`system.ts.a.${id}.why`); },
});

export const ACTIONS: Record<ActionId, Action> = {
  install: act("install", "lab tailscale install --apply", false, "lab tailscale install"),
  login: act("login", "tailscale up", false),
  start: act("start", "lab tailscale start --apply", false, "lab tailscale start"),
  restart: act("restart", "lab tailscale restart --apply", false, "lab tailscale restart"),
  down: act("down", "lab tailscale down --apply", true, "lab tailscale down"),
  stop: act("stop", "lab tailscale stop --apply", true, "lab tailscale stop"),
  uninstall: {
    id: "uninstall",
    danger: true,
    get title() { return t("system.ts.a.uninstall"); },
    get why() { return t("system.ts.a.uninstall.why"); },
    get plan() { return `lab uninstall --level 4${uninstallLang()}`; },
    get run() { return `lab uninstall --level 4${uninstallLang()} --apply`; },
  },
};

/** Hanya tindakan yang berlaku sekarang: yang dibutuhkan, yang sesekali berguna, dan yang memutus akses. */
const PLAN: Record<Phase, { now: ActionId[]; other: ActionId[]; cut: ActionId[] }> = {
  missing: { now: ["install"], other: [], cut: [] },
  login: { now: ["login"], other: ["restart"], cut: ["stop", "uninstall"] },
  stopped: { now: ["login"], other: ["start", "restart"], cut: ["stop", "uninstall"] },
  unknown: { now: ["start"], other: ["restart", "login"], cut: ["stop", "uninstall"] },
  running: { now: [], other: ["restart"], cut: ["down", "stop", "uninstall"] },
};

export function actionsFor(p: Phase): { now: Action[]; other: Action[]; cut: Action[] } {
  const x = PLAN[p];
  return { now: x.now.map((i) => ACTIONS[i]), other: x.other.map((i) => ACTIONS[i]), cut: x.cut.map((i) => ACTIONS[i]) };
}
