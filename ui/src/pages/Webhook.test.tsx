// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { setLang } from "../i18n";
import { setRole } from "../role";

let state: Record<string, unknown>;
vi.mock("../api", () => ({ get: async () => state, post: async () => ({}), errText: String, fmtTime: String }));

import Webhook from "./Webhook";

beforeEach(() => setLang("id"));
afterEach(() => { cleanup(); setRole("admin"); });
const show = async (hook: Record<string, unknown>) => {
  state = { configured: false, ...hook };
  render(<Webhook name="toko" steps={[{ id: "git_pull", label: "git pull" }]} />);
  await screen.findByRole("button", { name: "Aktifkan webhook" });
  return document.body.textContent ?? "";
};

it("shows the whole address for GitHub, ready to copy, when the public webhook is on", async () => {
  expect(await show({ public: "https://hook.contoh.com/hook/toko" })).toContain("https://hook.contoh.com/hook/toko");
  expect(screen.getByRole("button", { name: /Salin/ }).hasAttribute("data-read")).toBe(true);
  expect(screen.queryByRole("link", { name: "Buka Pengaturan" })).toBeNull();
});

it("otherwise says in one sentence where to turn it on", async () => {
  expect(await show({ public: "" })).toContain("GitHub belum bisa menjangkau Mac ini.");
  expect(screen.getByRole("link", { name: "Buka Pengaturan" }).getAttribute("href")).toBe("#/pengaturan/domain-publik");
  cleanup();
  expect(await show({ public: null })).toContain("tidak terbaca");
});

it("an operator cannot open Settings, so there is no link that leads nowhere", async () => {
  setRole("operator");
  expect(await show({ public: "" })).toContain("Minta admin");
  expect(screen.queryByRole("link", { name: "Buka Pengaturan" })).toBeNull();
});
