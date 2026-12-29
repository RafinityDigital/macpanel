// Pure model of the encrypted DNS card: the types of the `macpanel doh` response and the display decisions, without React so that it can be tested directly.

export type DohService = { name: string; dns: string[]; ours: boolean };

export type DohStatus = {
  installed: boolean;
  enabled: boolean;
  /** The chain was down for too long: plain DNS is used for now, and the guard switches back on its own. */
  held?: boolean;
  provider: string;
  providers: string[];
  agent: boolean;
  guard: boolean;
  snippet: boolean;
  upstream_ok: boolean;
  system_ok: boolean;
  services: DohService[];
  /** "warp" = full WARP is replacing the macOS DNS, so the chosen provider is not used. */
  taken_by?: string;
};

export type DohTest = {
  provider: string;
  plain: string;
  doh: string;
  system: string;
  intercepted: boolean;
  /** All apps is on, so plain DNS is answered through the connection: there is no path through the internet provider that can be tested. */
  carried?: boolean;
  system_uses_doh: boolean;
};

/** off = not turned on; on = on and the chain answers; broken = on but the chain does not answer; held = the guard uses plain DNS for the time being. */
export type DohPhase = "off" | "on" | "broken" | "held" | "warp";

export function dohPhase(d: DohStatus): DohPhase {
  if (!d.enabled) return "off";
  if (d.taken_by === "warp") return "warp";
  if (d.held) return "held";
  return d.upstream_ok && d.system_ok ? "on" : "broken";
}

/** Test result to show: intercepted, clean, no test needed, or no conclusion yet (DoH is not running yet or there is no answer). */
export type Verdict = "intercepted" | "clean" | "carried" | "unknown";

export const VERDICT_TONE = { intercepted: "warn", clean: "ok", carried: "ok", unknown: "warn" } as const;

export function testVerdict(r: DohTest): Verdict {
  if (r.carried) return "carried";
  if (!r.plain || !r.doh) return "unknown";
  return r.intercepted ? "intercepted" : "clean";
}

/** The providers that may be chosen: only the ones lab reports, with cloudflare as the default when it is there. */
export function defaultProvider(d: DohStatus): string {
  if (d.provider && d.providers.includes(d.provider)) return d.provider;
  return d.providers.includes("cloudflare") ? "cloudflare" : (d.providers[0] ?? "");
}

export function servicesLabel(s: DohService): "ours" | "auto" | "custom" {
  if (s.ours) return "ours";
  return s.dns.length ? "custom" : "auto";
}
