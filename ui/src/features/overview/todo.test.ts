import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { AlertItem } from "../../data";
import { setLang } from "../../i18n";
import { backupStatus, certStatus } from "../hardware/model";
import { cert } from "../sites/types";
import { alertHref } from "../alerts/AlertMenu";
import { importantOf, readBad } from "./hero";

const a = (id: string, level: "bad" | "warn", code: string, link: string): AlertItem => ({ id, level, code, link, title: id, detail: "" });

beforeEach(() => setLang("id"));
afterEach(() => setLang("id"));

describe("the heading of the Overview", () => {
  it("counts services that are down and important alerts, nothing twice and no small alerts", () => {
    const list = [a("disk", "warn", "disk.warn", "#/pantau"), a("svc-nginx", "bad", "svc.down", "#/aplikasi"), a("site-toko", "bad", "site.down", "#/website")];
    expect(importantOf([{ id: "nginx" }], list)).toBe(2);
    expect(importantOf([], [list[0]])).toBe(0);
  });
  it("a stale alert about a service that is down does not count: the list of services is fresher", () => {
    expect(importantOf([], [a("svc-nginx", "bad", "svc.down", "#/aplikasi")])).toBe(0);
  });
  it("what was marked as read leaves the heading, but is not forgotten; a service that is down still counts", () => {
    const read = (x: AlertItem): AlertItem => ({ ...x, read: true });
    const list = [read(a("vol-gone-/Volumes/x", "warn", "vol.gone", "#/pantau")), read(a("site-toko", "bad", "site.down", "#/website")), read(a("svc-nginx", "bad", "svc.down", "#/aplikasi"))];
    expect([importantOf([], list), readBad(list)]).toEqual([0, 1]);
    expect(importantOf([{ id: "nginx" }], list)).toBe(1);
  });
});

it("an alert opens the site or the service it is about, or its own page", () => {
  const href = (id: string, code: string, link: string) => alertHref(a(id, "bad", code, link));
  expect(href("site-toko", "site.down", "#/website")).toBe("#/website/toko");
  expect(href("site-app", "site.docker", "#/docker")).toBe("#/docker");
  expect(href("svc-nginx", "svc.down", "#/aplikasi")).toBe("#/aplikasi/nginx");
  expect(href("svc-unread", "svc.unread", "#/aplikasi")).toBe("#/aplikasi");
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
