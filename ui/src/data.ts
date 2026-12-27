import type { MemDetail } from "./features/overview/MemBreakdown";
import type { VolHistory, Volume } from "./features/volumes/model";
import { t, type Key } from "./i18n";
import { get } from "./api";
import { isOperator } from "./role";
import { useSharedPoll } from "./sharedPoll";
import type { Pt, RangeKey } from "./lib";

export interface NetNow {
  iface: string;
  label: string;
  ip: string;
  rx_bps: number;
  tx_bps: number;
}
export interface ProcInfo {
  name: string;
  cpu: number;
  rss_mb: number;
}
export interface SystemInfo {
  host: string;
  os: string;
  cores: number;
  mem_total: number;
  disk_total: number;
  disk_free: number;
  disk_purgeable?: number;
  volumes?: Volume[] | null;
  boot: number;
  load: [number, number, number];
  cpu: number;
  mem: number;
  mem_detail?: MemDetail | null;
  disk: number;
  sample_at: number;
  tailnet_ip: string;
  nets: NetNow[] | null;
  top: ProcInfo[] | null;
  top_mem?: ProcInfo[] | null;
  backup: { at: number; count: number; local_only: boolean; name: string } | null;
  /** The backup info could not be read yet because the disk of its location answers slowly; this is not "no backup yet". */
  backup_unknown?: boolean;
}
export interface NetSeries {
  iface: string;
  label: string;
  rx: Pt[];
  tx: Pt[];
  total_rx: number;
  total_tx: number;
}
export interface MetricsData {
  now: number;
  range: string;
  bucket: number;
  interval: number;
  cpu: Pt[];
  mem: Pt[];
  disk: Pt[];
  load: Pt[];
  nets: NetSeries[];
  vols?: VolHistory[];
}
export interface ServiceInfo {
  id: string;
  label: string;
  group: string;
  kind: string;
  version: string;
  state: "running" | "stopped" | "not_installed" | "error";
  port?: number;
  installed: boolean;
  ctl: boolean;
  optional: boolean;
  desc: string;
  has_log: boolean;
  autostart?: boolean | null;
  /** Stop turned it off, so it is not running on purpose. */
  off?: boolean;
}

export const useSystem = () => useSharedPoll("system", () => get<SystemInfo>("/api/system"), 15000);
export const useMetrics = (range: RangeKey) => useSharedPoll(`metrics:${range}`, () => get<MetricsData>(`/api/metrics?range=${range}`), 30000);
/** An operator may not read the state of the server; for them the list is empty, which the pages treat as unknown. */
export const useServices = () => useSharedPoll("services", () => (isOperator() ? Promise.resolve({ services: [] as ServiceInfo[] }) : get<{ services: ServiceInfo[] }>("/api/services")), 30000);

export const stateText: Record<ServiceInfo["state"], string> = { running: "svc.state.running", stopped: "svc.state.stopped", not_installed: "svc.state.not_installed", error: "svc.state.error" };
export const stateTone = (s: ServiceInfo["state"]) => (s === "running" ? "ok" : s === "error" ? "bad" : s === "stopped" ? "warn" : "mute") as "ok" | "bad" | "warn" | "mute";

/** A service that Stop turned off, or an optional one that is stopped, is off on purpose (not a problem): neutral tone, the text "Turned off". */
export function serviceView(s: Pick<ServiceInfo, "state" | "optional" | "off">): { text: string; tone: "ok" | "bad" | "warn" | "mute" } {
  if (s.state === "stopped" && (s.optional || s.off)) return { text: t("svc.state.off"), tone: "mute" };
  return { text: t(stateText[s.state] as Key), tone: stateTone(s.state) };
}

export interface AlertItem {
  id: string;
  level: "bad" | "warn";
  title: string;
  detail: string;
  link: string;
  code?: string;
  args?: Record<string, string | number>;
  /** When this event started, and whether this user has marked it as read. */
  since?: number;
  read?: boolean;
}
// alerts is kept from being null here: a single null response once left the whole app blank (App reads .length).
export const useAlerts = () => useSharedPoll("alerts", async () => {
  const r = await get<{ alerts: AlertItem[] | null; at: number; notify?: string; notify_code?: string }>("/api/alerts");
  return { ...r, alerts: r.alerts ?? [] };
}, 60000);
