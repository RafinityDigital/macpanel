import { afterEach, beforeEach, describe, expect, it } from "vitest";
import type { AlertItem } from "../../data";
import { setLang } from "../../i18n";
import { backupStatus, certStatus } from "../hardware/model";
import { cert } from "../sites/types";
import { todoOf } from "./hero";

const a = (id: string, level: "bad" | "warn", code: string, link: string): AlertItem => ({ id, level, code, link, title: id, detail: "" });

beforeEach(() => setLang("id"));
afterEach(() => setLang("id"));

describe("todoOf: yang perlu dicek di hero", () => {
  it("yang penting dulu, layanan mati paling atas, dan tidak ada yang dihitung dua kali", () => {
    const rows = todoOf([{ id: "nginx", label: "nginx" }], [a("disk", "warn", "disk.warn", "#/pantau"), a("svc-nginx", "bad", "svc.down", "#/aplikasi"), a("site-toko", "bad", "site.down", "#/website")]);
    expect(rows.map((r) => r.id)).toEqual(["svc-nginx", "site-toko", "disk"]);
    expect(rows.map((r) => r.href)).toEqual(["#/aplikasi/nginx", "#/website/toko", "#/pantau"]);
  });
  it("peringatan layanan mati yang sudah basi tidak tampil: daftar layanan lebih baru", () => {
    expect(todoOf([], [a("svc-nginx", "bad", "svc.down", "#/aplikasi")])).toEqual([]);
  });
  it("situs yang menunggu Docker tetap diarahkan ke Docker", () => {
    expect(todoOf([], [a("site-app", "warn", "site.docker", "#/docker")])[0].href).toBe("#/docker");
  });
});

it("sertifikat: daftar situs dan kartu kesehatan memakai ambang yang sama", () => {
  for (const d of [-3, 0, 1, 13, 14, 20, 90]) expect(cert(d).tone, String(d)).toBe(certStatus(d).tone);
});

it("backup mingguan otomatis tidak disebut lama sebelum jadwalnya lewat (sama dengan server: N hari + 12 jam)", () => {
  const now = 1_800_000_000;
  const b = (h: number) => ({ at: now - h * 3600, count: 1, local_only: false, name: "x", auto: true, every_days: 7 });
  expect(backupStatus(b(100), now).st.tone).toBe("ok");
  expect(backupStatus(b(181), now).st.tone).toBe("warn");
  expect(backupStatus({ ...b(40), auto: false }, now).st.tone).toBe("warn");
});
