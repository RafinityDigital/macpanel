/// <reference types="node" />
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { LOCALES, setLang } from "../../i18n";
import { appDesc, appNotes, SERVER_ERRORS } from "../../serverText";
import { errText, ApiError } from "../../api";
import { appSearchText } from "./appModel";

const goMessages = () => {
  const dir = "../internal/docker";
  const out: string[] = [];
  for (const f of readdirSync(dir).filter((n) => n.endsWith(".go") && !n.endsWith("_test.go"))) {
    for (const m of readFileSync(join(dir, f), "utf8").matchAll(/WriteError\(w, \d+, "((?:[^"\\]|\\.)*)"\)/g)) out.push(JSON.parse(`"${m[1]}"`));
  }
  return out;
};
const apps = () =>
  readdirSync("../cli/labcli/dockerapps")
    .filter((n) => n.endsWith(".json"))
    .map((n) => JSON.parse(readFileSync(join("../cli/labcli/dockerapps", n), "utf8")) as { id: string; desc: string; notes?: string });

describe("teks Docker dua bahasa", () => {
  afterEach(() => setLang("id"));

  it("setiap pesan WriteError di internal/docker terdaftar dan punya terjemahan en dan id", () => {
    const msgs = goMessages();
    expect(msgs.length).toBeGreaterThanOrEqual(15);
    for (const m of msgs) {
      const k = SERVER_ERRORS[m];
      expect(k, `pesan belum terdaftar: ${m}`).toBeTruthy();
      for (const l of ["en", "id"] as const) expect(LOCALES[l].messages[k], `${l}: ${k}`).toBeTruthy();
    }
    for (const text of Object.keys(SERVER_ERRORS)) expect(msgs, `tabel memuat pesan yang tidak ada di kode: ${text}`).toContain(text);
  });

  it("errText menerjemahkan pesan server menurut bahasa UI dan membiarkan pesan tak dikenal", () => {
    const e = new ApiError(400, "versi tidak valid", null);
    setLang("en");
    expect(errText(e)).toBe("Invalid version");
    expect(errText(new ApiError(500, "pesan baru yang belum ada", null))).toBe("pesan baru yang belum ada");
    expect(errText(new ApiError(422, "versi tidak valid", { output: "docker: boom" }))).toBe("Invalid version\ndocker: boom");
    setLang("id");
    expect(errText(e)).toBe("versi tidak valid");
  });

  it("setiap aplikasi bawaan punya deskripsi dan catatan di en dan id; teks id sama dengan manifest", () => {
    for (const a of apps()) {
      for (const l of ["en", "id"] as const) {
        expect(LOCALES[l].messages[`docker.app.${a.id}.d`], `${l}: ${a.id}.d`).toBeTruthy();
        if (a.notes) expect(LOCALES[l].messages[`docker.app.${a.id}.n`], `${l}: ${a.id}.n`).toBeTruthy();
      }
      expect(LOCALES.id.messages[`docker.app.${a.id}.d`]).toBe(a.desc);
      if (a.notes) expect(LOCALES.id.messages[`docker.app.${a.id}.n`]).toBe(a.notes);
      expect(LOCALES.en.messages[`docker.app.${a.id}.d`]).not.toBe(a.desc);
    }
  });

  it("appDesc dan appNotes: bawaan diterjemahkan, aplikasi dari sumber lain tetap teks aslinya", () => {
    setLang("en");
    expect(appDesc({ id: "mailpit", desc: "Penangkap email" })).toMatch(/^Email catcher/);
    expect(appDesc({ id: "pihak-ketiga", desc: "Teks asli" })).toBe("Teks asli");
    expect(appNotes({ id: "mailpit", desc: "", notes: "Arahkan" })).toMatch(/SMTP 127\.0\.0\.1/);
    expect(appNotes({ id: "mailpit", desc: "" })).toBe("");
    expect(appNotes({ id: "x", desc: "", notes: "Catatan x" })).toBe("Catatan x");
  });

  it("pencarian menemukan kata kunci bahasa UI maupun teks asli", () => {
    setLang("en");
    const a = { id: "vaultwarden", name: "Vaultwarden", desc: "Pengelola password pribadi", category: "productivity" } as never;
    const t = appSearchText(a).toLowerCase();
    expect(t).toContain("password manager");
    expect(t).toContain("pengelola");
  });

  it("teks alert yang tersembunyi untuk pembaca layar juga diterjemahkan (bukan judul mentah server)", () => {
    const src = readFileSync("src/features/alerts/AlertMenu.tsx", "utf8");
    expect(src).not.toMatch(/\{a\.title\}/);
    expect(src).toMatch(/alertTitle\(a\)/);
  });
});
