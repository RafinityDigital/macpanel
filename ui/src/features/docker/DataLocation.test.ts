import { describe, expect, it } from "vitest";
import { parseLoc } from "./DataLocation";

const ok = {
  current: { kind: "external", path: "/Volumes/SSD/colima/_disks/colima", mount: "/Volumes/SSD", name: "SSD" },
  bytes: 3_000_000_000,
  running: true,
  candidates: [
    { target: "internal", name: "Internal", fs: "apfs", free: 100, ok: true, reason: "" },
    { target: "/Volumes/HDD", name: "HDD", fs: "exfat", free: 100, ok: false, reason: "fs" },
  ],
  backup: null,
};

describe("Docker data location", () => {
  it("a valid shape is accepted", () => {
    expect(parseLoc(ok)?.current.name).toBe("SSD");
    expect(parseLoc({ ...ok, backup: { path: "/x", bytes: 1, at: 1 } })?.backup?.path).toBe("/x");
  });
  it("a wrong shape counts as unreadable", () => {
    expect(parseLoc(null)).toBeNull();
    expect(parseLoc({ ...ok, candidates: "x" })).toBeNull();
    expect(parseLoc({ ...ok, candidates: [{ target: 1 }] })).toBeNull();
    expect(parseLoc({ ...ok, current: {} })).toBeNull();
  });
  it("an unreadable size becomes 0 and a broken backup is ignored", () => {
    const r = parseLoc({ ...ok, bytes: "x", backup: { path: 5 } });
    expect(r?.bytes).toBe(0);
    expect(r?.backup).toBeNull();
  });
});
