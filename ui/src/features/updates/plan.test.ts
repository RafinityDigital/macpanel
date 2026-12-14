import { describe, expect, it } from "vitest";
import { needsPlan, pinnedSkipped, planTotal, type Plan } from "./plan";

const P: Plan = {
  target: "lib:all",
  requested: [{ name: "protobuf", from: "36.2", to: "37.0" }],
  dependents: [
    { name: "netdata", from: "2.13.0", to: "2.13.0_1" },
    { name: "bat", from: "0.26.1", to: "0.27.0" },
  ],
  pinned: [{ name: "mysql@8.4", from: "8.4.13.1", to: "8.4.13.1_1" }],
  restart: ["mysql@8.4", "netdata"],
  skipped: [],
  notes: ["pinned-skipped:postgresql@17,mysql@8.0"],
};

describe("rencana pembaruan", () => {
  it("total = diminta + pin yang ikut + dependent yang ikut", () => {
    expect(planTotal(P)).toBe(4);
  });
  it("hanya target Homebrew yang meminta rencana", () => {
    expect(needsPlan("lib:all", "homebrew")).toBe(true);
    expect(needsPlan("nginx", "homebrew")).toBe(true);
    expect(needsPlan("npm:9router", "npm")).toBe(false);
    expect(needsPlan("mise:pnpm", "mise")).toBe(false);
    expect(needsPlan("newver:php:8.7", "homebrew")).toBe(false);
  });
  it("pin yang dilewati brew dibaca dari catatan", () => {
    expect(pinnedSkipped(P)).toEqual(["postgresql@17", "mysql@8.0"]);
    expect(pinnedSkipped({ ...P, notes: [] })).toEqual([]);
  });
});
