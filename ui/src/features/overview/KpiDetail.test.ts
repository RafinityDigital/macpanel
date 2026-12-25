import { describe, expect, it } from "vitest";
import { loadLevel, physSeries, topProcs } from "./KpiDetail";

describe("loadLevel", () => {
  it("compared with the number of cores", () => {
    expect(loadLevel(1.4, 12)).toBe("light");
    expect(loadLevel(6.5, 12)).toBe("busy");
    expect(loadLevel(12.1, 12)).toBe("full");
    expect(loadLevel(3, 0)).toBe("light");
  });
});

describe("topProcs", () => {
  it("the top three, without idle or unnamed processes", () => {
    const r = topProcs([
      { name: "rpcs3", cpu: 180, rss_mb: 1 },
      { name: "", cpu: 50, rss_mb: 1 },
      { name: "nginx", cpu: 3, rss_mb: 1 },
      { name: "idle", cpu: 0, rss_mb: 1 },
      { name: "go", cpu: 2, rss_mb: 1 },
      { name: "node", cpu: 1, rss_mb: 1 },
    ]);
    expect(r.map((p) => p.name)).toEqual(["rpcs3", "nginx", "go"]);
    expect(topProcs(null)).toEqual([]);
  });
});

describe("physSeries", () => {
  it("adds up the physical interfaces per point in time and skips utun (Tailscale/WARP) so that nothing counts twice", () => {
    const r = physSeries([
      { iface: "en1", label: "LAN", rx: [[10, 100], [40, 200]], tx: [], total_rx: 1000, total_tx: 50 },
      { iface: "en0", label: "Ethernet", rx: [[10, 5]], tx: [], total_rx: 10, total_tx: 1 },
      { iface: "utun4", label: "Tailscale", rx: [[10, 999]], tx: [], total_rx: 9999, total_tx: 9999 },
    ]);
    expect(r.rx).toEqual([[10, 105], [40, 200]]);
    expect([r.totalRx, r.totalTx]).toEqual([1010, 51]);
  });
});

import { topMem } from "./KpiDetail";
describe("topMem", () => {
  it("the order from the server is kept, RSS 0 and unnamed are skipped", () => {
    const r = topMem([
      { name: "python3", cpu: 0, rss_mb: 576 },
      { name: "", cpu: 0, rss_mb: 400 },
      { name: "Chrome", cpu: 0, rss_mb: 410 },
      { name: "x", cpu: 0, rss_mb: 0 },
      { name: "VM", cpu: 0, rss_mb: 300 },
      { name: "y", cpu: 0, rss_mb: 100 },
    ]);
    expect(r.map((p) => p.name)).toEqual(["python3", "Chrome", "VM"]);
  });
});
