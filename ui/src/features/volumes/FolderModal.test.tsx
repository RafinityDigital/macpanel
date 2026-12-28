// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
let replies: Record<string, unknown>;
vi.mock("../../api", () => ({
  get: async (u: string) => { const r = replies[u]; if (r instanceof Error) throw r; return r; },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
}));

import FolderModal, { trail } from "./FolderModal";

afterEach(cleanup);
const at = (p: string) => `/api/sys/folder?path=${encodeURIComponent(p)}`;
const item = (name: string, more: object = {}) => ({ name, dir: true, bytes: 5e9, files: 1, changed: 7, opened: 0, complete: true, ...more });

it("goes into a folder and back, and a refusal can be left again", async () => {
  setLang("id");
  replies = {
    [at("~/Library/Application Support")]: { path: "", total: 9e9, complete: false, more: 2, more_bytes: 100, rows: [item("Contoh"), item("Alat.app", { dir: false, opened: 8 }), item("Kunci", { complete: false, bytes: 1e6 })] },
    [at("~/Library/Application Support/Contoh")]: new Error("macOS menolak akses ke folder ini"),
  };
  render(<FolderModal root="~/Library/Application Support" onClose={() => {}} />);
  await screen.findByText("Alat.app");
  const text = () => document.body.textContent ?? "";
  expect(text()).toContain("Paling sedikit");
  expect(text()).toContain("Dibuka t8");
  expect(text()).toContain("Berubah t7");
  expect(text()).toContain("≥ ");
  expect(text()).toContain("2 item kecil lain");
  expect(screen.queryByRole("button", { name: /Alat/ })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: /^Contoh/ }));
  await waitFor(() => expect(text()).toContain("macOS menolak akses"));
  expect(text()).not.toContain("Alat.app");
  fireEvent.click(screen.getByRole("button", { name: "~/Library/Application Support" }));
  await screen.findByText("Alat.app");
});

it("the path starts at the folder that was opened", () => {
  expect(trail("~", "~")).toEqual([{ label: "~", path: "~" }]);
  expect(trail("/opt/homebrew/Cellar", "/opt/homebrew/Cellar/a/b").map((x) => x.path)).toEqual(["/opt/homebrew/Cellar", "/opt/homebrew/Cellar/a", "/opt/homebrew/Cellar/a/b"]);
});
