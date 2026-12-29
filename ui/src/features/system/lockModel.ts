/** Output of `macpanel dns status`: where dnsmasq runs from and what it answers. Codes only; the sentences are in i18n (system.dnslock.*). */
export interface DnsLock {
  state: "locked" | "open" | "absent";
  version: string;
  brew: string;
  /** Current Tailscale address of this Mac; empty when Tailscale is off. */
  tailnet: string;
  update: ("address" | "silent" | "suffix" | "old" | "version" | "script")[];
  plan: { tlds: string[]; answer: string; listen: string[]; servers: string[] } | null;
  old_address: string;
  /** Why lab cannot lock it yet; translated by errMsg. */
  problem: string;
}
export type Reach = "" | "tailnet" | "local";

export const forDevices = (d: DnsLock) => (d.plan?.listen.length ?? 1) > 1;

/** Sent only when the choice was changed: without it lab keeps what is in use now. */
export const reachOf = (d: DnsLock, devices: boolean): Reach => (devices === forDevices(d) ? "" : devices ? "tailnet" : "local");

/** The address that will be answered with the choice made in the form. */
export const answerOf = (d: DnsLock, devices: boolean) => (devices === forDevices(d) ? (d.plan?.answer ?? "") : devices ? d.tailnet : "127.0.0.1");

/** Locked, but something changed since. */
export const stale = (d: DnsLock) => d.state === "locked" && d.update.length > 0;

export const doKey = (d: DnsLock) => (stale(d) ? "update" : d.state === "locked" ? "change" : d.state === "open" ? "lock" : "start");

/** Locked and nothing changed: only Tailscale devices can still be switched, and that needs an address. */
export const canApply = (d: DnsLock) => !d.problem && (d.state !== "locked" || stale(d) || !!d.tailnet || forDevices(d));
