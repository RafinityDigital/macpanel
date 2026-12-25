/// <reference types="node" />
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { LOCALES, setLang } from "../../i18n";
import { appDesc, appNotes, matchServerText } from "../../serverText";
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

describe("Docker texts in two languages", () => {
  afterEach(() => setLang("id"));

  it("every WriteError message in internal/docker has an err.* code with en and id translations", () => {
    const msgs = goMessages();
    expect(msgs.length).toBeGreaterThanOrEqual(15);
    for (const m of msgs) {
      const k = matchServerText("err.", m)?.key ?? "";
      expect(k, `message is not registered: ${m}`).toMatch(/^err\./);
      for (const l of ["en", "id"] as const) expect(LOCALES[l].messages[k], `${l}: ${k}`).toBeTruthy();
    }
  });

  it("errText translates server messages into the UI language and leaves unknown messages alone", () => {
    const e = new ApiError(400, "versi tidak valid", null);
    setLang("en");
    expect(errText(e)).toBe("invalid version");
    expect(errText(new ApiError(500, "pesan baru yang belum ada", null))).toBe("pesan baru yang belum ada");
    expect(errText(new ApiError(422, "versi tidak valid", { output: "docker: boom" }))).toBe("invalid version\ndocker: boom");
    setLang("id");
    expect(errText(e)).toBe("versi tidak valid");
  });

  it("every built-in app has a description and notes in en and id; the id text equals the manifest", () => {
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

  it("appDesc and appNotes: built-in apps are translated, apps from other sources keep their own text", () => {
    setLang("en");
    expect(appDesc({ id: "mailpit", desc: "Penangkap email" })).toMatch(/^Email catcher/);
    expect(appDesc({ id: "pihak-ketiga", desc: "Teks asli" })).toBe("Teks asli");
    expect(appNotes({ id: "mailpit", desc: "", notes: "Arahkan" })).toMatch(/SMTP 127\.0\.0\.1/);
    expect(appNotes({ id: "mailpit", desc: "" })).toBe("");
    expect(appNotes({ id: "x", desc: "", notes: "Catatan x" })).toBe("Catatan x");
  });

  it("search finds keywords in the UI language and in the original text", () => {
    setLang("en");
    const a = { id: "vaultwarden", name: "Vaultwarden", desc: "Pengelola password pribadi", category: "productivity" } as never;
    const t = appSearchText(a).toLowerCase();
    expect(t).toContain("password manager");
    expect(t).toContain("pengelola");
  });

  it("the hidden alert text for screen readers is translated too (not the raw server title)", () => {
    const src = readFileSync("src/features/alerts/AlertMenu.tsx", "utf8");
    expect(src).not.toMatch(/\{a\.title\}/);
    expect(src).toMatch(/alertTitle\(a\)/);
  });
});
