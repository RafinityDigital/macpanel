import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { AlertItem } from "../../data";
import { setLang } from "../../i18n";
import { backupStatus, certStatus } from "../hardware/model";
import { cert } from "../sites/types";
import { readBad, todoOf } from "./hero";

const a = (id: string, level: "bad" | "warn", code: string, link: string): AlertItem => ({ id, level, code, link, title: id, detail: "" });

beforeEach(() => setLang("id"));
afterEach(() => setLang("id"));

describe("todoOf: what needs checking in the hero", () => {
  it("important ones first, services that are down at the very top, and nothing counted twice", () => {
    const rows = todoOf([{ id: "nginx", label: "nginx" }], [a("disk", "warn", "disk.warn", "#/pantau"), a("svc-nginx", "bad", "svc.down", "#/aplikasi"), a("site-toko", "bad", "site.down", "#/website")]);
    expect(rows.map((r) => r.id)).toEqual(["svc-nginx", "site-toko", "disk"]);
    expect(rows.map((r) => r.href)).toEqual(["#/aplikasi/nginx", "#/website/toko", "#/pantau"]);
  });
  it("a stale alert about a service that is down does not show: the list of services is fresher", () => {
    expect(todoOf([], [a("svc-nginx", "bad", "svc.down", "#/aplikasi")])).toEqual([]);
  });
  it("what was marked as read leaves the hero; an important one that is not solved is still counted", () => {
    const read = (x: AlertItem): AlertItem => ({ ...x, read: true });
    const list = [read(a("vol-gone-/Volumes/x", "warn", "vol.gone", "#/pantau")), read(a("site-toko", "bad", "site.down", "#/website")), read(a("svc-nginx", "bad", "svc.down", "#/aplikasi")), a("mem", "warn", "mem.high", "#/pantau")];
    expect(todoOf([], list).map((r) => r.id)).toEqual(["mem"]);
    expect(readBad(list)).toBe(1);
    expect(todoOf([{ id: "nginx", label: "nginx" }], list).map((r) => r.id)).toEqual(["svc-nginx", "mem"]);
  });
  it("a site that waits for Docker still points to Docker", () => {
    expect(todoOf([], [a("site-app", "warn", "site.docker", "#/docker")])[0].href).toBe("#/docker");
  });
});

it("certificates: the site list and the health card use the same threshold", () => {
  for (const d of [-3, 0, 1, 13, 14, 20, 90]) expect(cert(d).tone, String(d)).toBe(certStatus(d).tone);
});

it("an automatic weekly backup is not called overdue before its schedule has passed (same as the server: N days + 12 hours)", () => {
  const now = 1_800_000_000;
  const b = (h: number) => ({ at: now - h * 3600, count: 1, local_only: false, name: "x", auto: true, every_days: 7 });
  expect(backupStatus(b(100), now).st.tone).toBe("ok");
  expect(backupStatus(b(181), now).st.tone).toBe("warn");
  expect(backupStatus({ ...b(40), auto: false }, now).st.tone).toBe("warn");
});
