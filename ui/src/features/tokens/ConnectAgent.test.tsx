// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setLang } from "../../i18n";
import { CLAUDE_ADD, ConnectAgent, MCP_JSON } from "./ConnectAgent";

const written: string[] = [];
beforeEach(() => {
  written.length = 0;
  vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: async (s: string) => void written.push(s) } });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); setLang("id"); });

it.each(["id", "en"] as const)("%s: folded, names the token file, and never shows a token in an example", (lang) => {
  setLang(lang);
  render(<ConnectAgent />);
  const fold = document.querySelector("details")!;
  expect(fold.open).toBe(false);
  expect(fold.textContent).toContain("~/.config/macpanel/token");
  expect(fold.textContent).toContain(lang === "id" ? "Mulailah dengan token tingkat Hanya-baca" : "Start with a Read-only token");
  expect(fold.textContent).not.toMatch(/PANEL_TOKEN|--token|mpt_|Bearer/);
});

it("both examples can be copied as they are", async () => {
  render(<ConnectAgent />);
  for (const b of screen.getAllByRole("button", { hidden: true })) fireEvent.click(b);
  await waitFor(() => expect(written).toEqual([CLAUDE_ADD, MCP_JSON]));
  expect(JSON.parse(MCP_JSON)).toEqual({ mcpServers: { macpanel: { command: "/opt/homebrew/bin/panelctl", args: ["mcp"] } } });
});

it("the guide it points to exists in both languages and gives the same command", () => {
  render(<ConnectAgent />);
  const name = screen.getByRole("link", { hidden: true }).getAttribute("href")!.replace("#/dokumen/", "");
  for (const dir of ["", "en/"]) expect(readFileSync(join(__dirname, "../../../../docs/guide", dir + name), "utf8")).toContain(CLAUDE_ADD);
});
