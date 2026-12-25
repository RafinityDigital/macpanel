// @vitest-environment jsdom
/// <reference types="node" />
import { readFileSync } from "node:fs";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLang } from "../i18n";

const base = { pinned: false, major: false, upgradable: false, note: "" };
const updates = [
  { ...base, kind: "panel", source: "git", name: "MacPanel", from: "abc1234", to: "def5678", target: "panel", note: "deploy", behind: 3 },
  { ...base, kind: "runtime", source: "homebrew", name: "php", from: "8.5.1", to: "9.0.0", target: "php", note: "major", major: true, action_page: "runtime" },
];
const all = { updates, pins: [], errors: [], checked: 0 };
let resp: object;
vi.mock("../api", () => ({
  get: async (u: string) => (u === "/api/updates/auto" ? { enabled: false, mode: "notify", every: "weekly", day: "sun", time: "04:00", now: 1, state: "off", next: 0, missed: 0, retry: 0, waiting: [], waiting_why: "", hold: null, last: null, backup_ok: true, log: "" } : resp),
  post: async () => ({}),
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));

import Updates, { PANEL_UPDATE } from "./Updates";

beforeEach(() => { resp = all; });
afterEach(() => { cleanup(); setLang("id"); });

it("the MacPanel update gives a complete command to copy, not 'make deploy', which does not fetch the new version", async () => {
  setLang("id");
  render(<Updates />);
  expect(await screen.findByText(PANEL_UPDATE)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Salin.*MacPanel/ })).toBeTruthy();
  expect(screen.getByText("3 commit baru")).toBeTruthy();
  expect(document.body.textContent).not.toContain("make deploy");
});

it("the command is the same as the one `lab update check` prints", () => {
  const cli = /PANEL_UPDATE = f"cd \{OPS\}\/panel && ([^"]+)"/.exec(readFileSync("../cli/labcli/update.py", "utf8"))?.[1];
  expect(cli).toBeTruthy();
  expect(PANEL_UPDATE).toBe(`cd ~/MacPanel/server/panel && ${cli}`);
});

it("a major version that is handled on another page ends in a link to that page, not a disabled button", async () => {
  render(<Updates />);
  const li = (await screen.findByText("php", { selector: ".up-name" })).closest("li") as HTMLElement;
  const act = li.querySelector(".up-act") as HTMLElement;
  expect(act.querySelector("a.btn")?.getAttribute("href")).toBe("#/runtime");
  expect(li.querySelectorAll('a[href="#/runtime"]')).toHaveLength(1);
  expect([...act.querySelectorAll("button")].some((b) => b.disabled)).toBe(false);
});

it("says that MacPanel is up to date only when the server compared the versions", async () => {
  const rest = { ...all, updates: [updates[1]], panel: "v0.2.0" };
  resp = rest;
  render(<Updates />);
  expect(await screen.findByText("MacPanel v0.2.0 sudah versi terbaru.")).toBeTruthy();
  cleanup();
  for (const r of [{ ...rest, panel: "", errors: ["panel"] }, { ...rest, panel: undefined }, { ...all, panel: "v0.1.0" }]) {
    resp = r;
    render(<Updates />);
    await screen.findByText("php", { selector: ".up-name" });
    expect(document.body.textContent).not.toContain("sudah versi terbaru");
    cleanup();
  }
});

it("the button on the About card opens the MacPanel row, under the name that lab gives it", async () => {
  const name = /kind="panel", source="git", name="([a-z]+)"/.exec(readFileSync("../cli/labcli/updatecheck.py", "utf8"))?.[1];
  expect(/href="#\/pembaruan\/([a-z]+)"/.exec(readFileSync("src/features/about/AboutCard.tsx", "utf8"))?.[1]).toBe(name);
  resp = { ...all, updates: updates.map((u) => (u.kind === "panel" ? { ...u, name } : u)) };
  render(<Updates sub={name} />);
  await screen.findByText(PANEL_UPDATE);
  expect(screen.getByRole("button", { name: /^MacPanel ?1$/ }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.queryByText("php", { selector: ".up-name" })).toBeNull();
});
