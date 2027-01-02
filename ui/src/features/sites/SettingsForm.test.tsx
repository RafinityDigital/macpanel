// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const asked: string[] = [];
const sent: { path: string; body: Record<string, unknown> }[] = [];
vi.mock("../../api", () => ({
  get: async (p: string) => {
    asked.push(p);
    return p === "/api/php" ? { php: [{ version: "8.3", installed: true }, { version: "8.5", installed: true }] } : { default: "8.5", installed: ["8.5"] };
  },
  post: async (path: string, body: Record<string, unknown>) => (sent.push({ path, body }), {}),
  errText: String,
}));

import { setLang, t } from "../../i18n";
import { setRole } from "../../role";
import { SettingsForm } from "./SettingsForm";
import type { Model } from "./types";

const model: Model = { mode: "php", target: "/srv/www/toko/public", php: "8.3", preset: "laravel", rewrites: [], max_body_mb: 64, read_timeout_s: 60, force_https: true, gzip: true };
const show = async (m: Model = model) => {
  await act(async () => { render(<SettingsForm name="toko" kind="template" initial={m} system={false} section="umum" onSaved={() => {}} />); });
  const off = (key: string) => (screen.getByLabelText(t(key)) as HTMLInputElement).disabled;
  return { off, note: screen.queryByText(t("dev.set.operatorLocked")) };
};

beforeEach(() => {
  setLang("id");
  asked.length = sent.length = 0;
});
afterEach(() => {
  cleanup();
  setRole("admin");
});

describe("General settings of a site for an operator", () => {
  it("type, folder and port are locked, with one sentence that says who can change them; the rest is open and is saved", async () => {
    setRole("operator");
    const { off, note } = await show();
    expect([off("dev.site.kind"), off("dev.site.folder")]).toEqual([true, true]);
    expect(note).toBeTruthy();
    const php = screen.getByLabelText(t("dev.site.phpVer")) as HTMLSelectElement;
    expect([php.disabled, [...php.options].map((o) => o.value)]).toEqual([false, ["8.3", "8.5"]]);
    fireEvent.change(php, { target: { value: "8.5" } });
    await act(async () => { fireEvent.submit(document.querySelector("form")!); });
    expect(sent[0].body).toMatchObject({ mode: "php", target: "/srv/www/toko/public", php: "8.5" });
    expect(asked).toEqual(["/api/php"]); // the other list is closed to operators
  });
  it("so is the port of an app", async () => {
    setRole("operator");
    expect((await show({ ...model, mode: "proxy", target: "3000", php: "", preset: "" })).off("dev.site.appPort")).toBe(true);
  });
  it("an admin changes everything, and reads no extra sentence", async () => {
    const { off, note } = await show();
    expect([off("dev.site.kind"), off("dev.site.folder"), note]).toEqual([false, false, null]);
  });
});
