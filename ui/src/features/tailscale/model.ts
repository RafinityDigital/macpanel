import { t } from "../../i18n";
import { uninstallLang } from "../uninstall/model";

// Tailscale tab: the panel only reads the status and shows commands; those that change something are run by hand in Terminal.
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
  /** Tailscale.app is installed. An old server does not send it: see viaApp. */
  app?: boolean;
  daemon_plist: boolean;
  tailnet: Tailnet | null;
  error: string | null;
  devices?: TsDevice[];
  /** True when the device list is unreadable (this does not mean that there are no devices). */
  devices_failed?: boolean;
}

export type Phase = "missing" | "running" | "stopped" | "login" | "unknown";

/** Tailscale from Tailscale.app, not the Homebrew package: `macpanel tailscale` refuses to manage it, so its commands must not be suggested. */
export const viaApp = (i: TsInfo): boolean => !i.formula && (i.app ?? !!i.tailnet);

export function phase(i: TsInfo): Phase {
  const s = i.tailnet?.state;
  if (!i.formula && !s && !viaApp(i)) return "missing";
  if (s === "Running") return "running";
  if (s === "NeedsLogin" || s === "NeedsMachineAuth") return "login";
  if (s === "Stopped" || s === "Starting" || s === "NoState") return "stopped";
  return "unknown";
}

/** Short device name: the first label of the MagicDNS name. */
export const shortName = (n: string | null | undefined) => (n ?? "").split(".")[0];

/** Online ones first, this Mac at the top, then by name. */
export function sortDevices(l: readonly TsDevice[]): TsDevice[] {
  return [...l].sort((a, b) => Number(b.online) - Number(a.online) || Number(b.self) - Number(a.self) || a.name.localeCompare(b.name));
}

export const osName = (os: string) => (os === "linux" ? "Linux" : os === "windows" ? "Windows" : os === "android" ? "Android" : os);

export type ActionId = "install" | "login" | "start" | "restart" | "down" | "stop" | "uninstall";

export interface Action {
  id: ActionId;
  title: string;
  why: string;
  plan?: string; // without --apply: plan only
  run: string;
  danger: boolean; // cuts remote access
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
  install: act("install", "macpanel tailscale install --apply", false, "macpanel tailscale install"),
  login: act("login", "tailscale up", false),
  start: act("start", "macpanel tailscale start --apply", false, "macpanel tailscale start"),
  restart: act("restart", "macpanel tailscale restart --apply", false, "macpanel tailscale restart"),
  down: act("down", "macpanel tailscale down --apply", true, "macpanel tailscale down"),
  stop: act("stop", "macpanel tailscale stop --apply", true, "macpanel tailscale stop"),
  uninstall: {
    id: "uninstall",
    danger: true,
    get title() { return t("system.ts.a.uninstall"); },
    get why() { return t("system.ts.a.uninstall.why"); },
    get plan() { return `macpanel uninstall --level 4${uninstallLang()}`; },
    get run() { return `macpanel uninstall --level 4${uninstallLang()} --apply`; },
  },
};

/** Only actions that apply now: the needed ones, the occasionally useful ones and those that cut access. */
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
