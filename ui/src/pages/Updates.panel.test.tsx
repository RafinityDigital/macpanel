// @vitest-environment jsdom
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { setLang } from "../i18n";

const base = { pinned: false, major: false, upgradable: false, note: "" };
const updates = [
  { ...base, kind: "panel", source: "git", name: "MacPanel", from: "abc1234", to: "def5678", target: "panel", note: "deploy", behind: 3 },
  { ...base, kind: "runtime", source: "homebrew", name: "php", from: "8.5.1", to: "9.0.0", target: "php", note: "major", major: true, action_page: "runtime" },
];
vi.mock("../api", () => ({
  get: async (u: string) => (u === "/api/updates/auto" ? { enabled: false, mode: "notify", every: "weekly", day: "sun", time: "04:00", now: 1, state: "off", next: 0, missed: 0, retry: 0, waiting: [], waiting_why: "", hold: null, last: null, backup_ok: true, log: "" } : { updates, pins: [], errors: [], checked: 0 }),
  post: async () => ({}),
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));

import Updates, { PANEL_UPDATE } from "./Updates";

afterEach(() => { cleanup(); setLang("id"); });

it("pembaruan MacPanel memberi perintah lengkap yang bisa disalin, bukan 'make deploy' yang tidak mengambil versi baru", async () => {
  setLang("id");
  render(<Updates />);
  expect(await screen.findByText(PANEL_UPDATE)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Salin.*MacPanel/ })).toBeTruthy();
  expect(screen.getByText("3 commit baru")).toBeTruthy();
  expect(document.body.textContent).not.toContain("make deploy");
});

it("perintahnya sama dengan yang dicetak `lab update check`", () => {
  const cli = /PANEL_UPDATE = f"cd \{OPS\}\/panel && ([^"]+)"/.exec(readFileSync("../cli/labcli/update.py", "utf8"))?.[1];
  expect(cli).toBeTruthy();
  expect(PANEL_UPDATE).toBe(`cd ~/MacPanel/server/panel && ${cli}`);
});

it("versi mayor yang ditangani di halaman lain berakhir di tautan ke halaman itu, bukan tombol mati", async () => {
  render(<Updates />);
  const li = (await screen.findByText("php", { selector: ".up-name" })).closest("li") as HTMLElement;
  const act = li.querySelector(".up-act") as HTMLElement;
  expect(act.querySelector("a.btn")?.getAttribute("href")).toBe("#/runtime");
  expect(li.querySelectorAll('a[href="#/runtime"]')).toHaveLength(1);
  expect([...act.querySelectorAll("button")].some((b) => b.disabled)).toBe(false);
});
