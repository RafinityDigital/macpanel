// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import { setLang, t } from "../../i18n";
import NetSection from "../netmon/NetSection";
import HardwareSection from "./HardwareSection";

const now = Math.floor(Date.now() / 1000);
const hw = (source: string, series: Record<string, unknown> = {}) => ({
  now: { at: now, source, temps: {}, fan: null, power: null, mem: source === "none" ? null : { pressure_pct: 40, swap_used_mb: 1536, swap_total_mb: 2048 }, thermal: null, errors: source === "none" ? ["macmon tidak terpasang"] : [] },
  stale: false, ssd: null, forecast: { ok: false, pct_per_day: 0, r2: 0, span_days: 0 }, range: "1h", bucket: 30, interval: 30, series, peak: {}, samples: 0, throttled_samples: 0,
  thresholds: { cpu_warn: 85, cpu_bad: 95, ssd_warn: 60, ssd_bad: 70, press_warn: 60, press_bad: 80, swap_mb: 4096 },
});

beforeEach(() => {
  gets = {};
  setLang("id");
});
afterEach(cleanup);

it("without a sensor: every chart states the reason and does not promise a chart that will never appear", async () => {
  gets["/api/hw"] = hw("none");
  render(<HardwareSection range="1h" />);
  await waitFor(() => expect(screen.getAllByText(t("system.hw.idle"))).toHaveLength(6)); // temperature, load, disk, power, fan, memory pressure
  expect(document.body.textContent).not.toContain("titik terkumpul");
});

it("a sensor but no history yet: the number of points and their interval are stated; swap uses the panel's units", async () => {
  gets["/api/hw"] = hw("macmon");
  render(<HardwareSection range="1h" />);
  await waitFor(() => expect(screen.getAllByText(t("system.chart.notEnoughBody", { n: 0, sec: 30 }))).toHaveLength(6));
  expect(document.body.textContent).toContain("1,5 GB");
});

it("internet latency: the interval between points comes from the server (60 seconds), not from a hardcoded 30 seconds", async () => {
  gets["/api/netmon"] = { now: { at: now, tailscale: null, internet: { ok: false, ms: null }, dns_local: null, dns_public: null, errors: [] }, stale: false, range: "1h", bucket: 60, interval: 60, series: {}, samples: 0, ts_down: 0, inet_down: 0, dns_local_down: 0, dns_local_n: 0, inet_max_ms: 0, thresholds: { slow_ms: 300 } };
  render(<NetSection range="1h" />);
  expect(await screen.findByText(/tiap 60 detik/)).toBeTruthy();
});
