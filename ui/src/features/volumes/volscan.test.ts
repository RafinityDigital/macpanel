import { describe, expect, it } from "vitest";
import type { Volume } from "./model";
import {
  fullPath,
  parseScans,
  pickable,
  showInternal,
  validSel,
  volsFor,
} from "./volscan";

const v = (name: string, mount: string, kind: Volume["kind"]): Volume => ({
  name,
  mount,
  kind,
  device: "",
  fs: "apfs",
  bus: "",
  ssd: null,
  removable: false,
  readonly: false,
  total: 100,
  free: 50,
  used: 50,
});
const VOLS = [
  v("Macintosh HD", "/System/Volumes/Data", "internal"),
  v("SSD", "/Volumes/SSD", "external"),
  v("HDD", "/Volumes/HDD", "external"),
  v("NAS", "/Volumes/NAS", "network"),
];

describe("pilihan disk", () => {
  it("hanya internal dan eksternal yang bisa dipilih", () => {
    expect(pickable(VOLS).map((x) => x.name)).toEqual([
      "Macintosh HD",
      "SSD",
      "HDD",
    ]);
  });
  it("pilihan basi (disk dicabut) kembali ke semua", () => {
    expect(validSel("/Volumes/SSD", VOLS)).toBe("/Volumes/SSD");
    expect(validSel("/Volumes/Hilang", VOLS)).toBe("all");
    expect(validSel("/Volumes/NAS", VOLS)).toBe("all");
    expect(validSel("internal", VOLS)).toBe("internal");
  });
  it("disk yang tampil per pilihan", () => {
    expect(volsFor("all", VOLS)).toHaveLength(3);
    expect(volsFor("internal", VOLS).map((x) => x.name)).toEqual([
      "Macintosh HD",
    ]);
    expect(volsFor("/Volumes/HDD", VOLS).map((x) => x.name)).toEqual(["HDD"]);
  });
  it("alat internal hanya di semua dan internal", () => {
    expect(showInternal("all")).toBe(true);
    expect(showInternal("internal")).toBe(true);
    expect(showInternal("/Volumes/SSD")).toBe(false);
  });
});

describe("hasil telusur", () => {
  const ok = {
    at: 1,
    mount: "/Volumes/SSD",
    name: "SSD",
    dirs: [{ name: "PS3", bytes: 9 }],
    large: [{ path: "PS3/a.iso", bytes: 9, age_days: 0 }],
    large_total: 9,
    complete: true,
    unreadable: [],
    truncated: false,
  };
  it("entri valid diterima, yang rusak atau kuncinya tidak cocok dibuang", () => {
    const r = parseScans({
      scans: {
        "/Volumes/SSD": ok,
        "/Volumes/X": ok,
        "/Volumes/Y": { mount: "/Volumes/Y" },
      },
    });
    expect(Object.keys(r)).toEqual(["/Volumes/SSD"]);
    expect(parseScans(null)).toEqual({});
    expect(parseScans({ scans: "x" })).toEqual({});
  });
  it("jalur salin = titik pasang + jalur relatif", () => {
    expect(fullPath("/Volumes/SSD - Ext/", "/PS3/a.iso")).toBe(
      "/Volumes/SSD - Ext/PS3/a.iso",
    );
  });
});
