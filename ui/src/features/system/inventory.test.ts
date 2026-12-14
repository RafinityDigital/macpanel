import { describe, expect, it } from "vitest";
import { INV_KINDS, invSummary, invText, usedByText, type InvRow } from "./inventory";

const r = (name: string, kind: InvRow["kind"], extra: Partial<InvRow> = {}): InvRow => ({ name, version: "1", kind, service: false, cask: false, pinned: false, on_request: true, used_by: [], used_by_count: 0, outdated: false, latest: "", desc: "", ...extra });

const ROWS = [
  r("mailpit", "app", { service: true, outdated: true, latest: "2" }),
  r("iterm2", "app", { cask: true }),
  r("php@8.3", "runtime"),
  r("gh", "tool"),
  r("protobuf", "lib", { on_request: false, used_by: ["mysql@8.4", "netdata"], used_by_count: 2 }),
  r("mysql@8.4", "app", { service: true, pinned: true }),
];

describe("inventaris paket terpasang", () => {
  it("jenis sama dengan klasifikasi updatecheck (app = layanan atau cask)", () => {
    expect(INV_KINDS).toEqual(["app", "runtime", "tool", "lib"]);
  });
  it("ringkasan menghitung usang, pin, dan dipasang otomatis", () => {
    expect(invSummary(ROWS)).toEqual({ total: 6, outdated: 1, pinned: 1, auto: 1 });
  });
  it("pencarian juga menemukan pustaka lewat pemakainya", () => {
    expect(invText(ROWS[4]!)).toContain("mysql@8.4");
  });
  it("dipakai oleh diringkas", () => {
    const many = r("openssl@3", "lib", { used_by: ["a", "b", "c", "d"], used_by_count: 25 });
    expect(usedByText(many)).toEqual({ names: ["a", "b", "c"], more: 22 });
    expect(usedByText(ROWS[4]!)).toEqual({ names: ["mysql@8.4", "netdata"], more: 0 });
  });
});
