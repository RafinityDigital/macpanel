// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { RunHistory } from "./runs";

let tasks: RunHistory[];
vi.mock("../../api", async (orig) => ({ ...(await orig<object>()), get: async () => ({ tasks }) }));

import { RunsDialog } from "./RunsDialog";

const run = (start: number, state: "ok" | "failed" | "running" | "stopped" | "cut", over = {}) => ({ start, end: state === "running" || state === "cut" ? null : start + 75, code: state === "ok" ? 0 : state === "failed" ? 7 : null, state, output: "", ...over });
const base = { name: "malam", recording: true, now: 5000, day: { runs: 5, failed: 2, median: 75, longest: 3700 } };

beforeEach(() => {
  setLang("id");
  tasks = [{ ...base, runs: [run(4990, "running"), run(4000, "failed", { output: "no such table" }), run(3000, "failed"), run(2000, "stopped"), run(1000, "cut"), run(900, "ok")] }];
});
afterEach(() => { cleanup(); setLang("id"); });

it("says how often, how long and why it failed", async () => {
  render(<RunsDialog kind="job" name="malam" onClose={() => {}} />);
  await screen.findByText("Sedang berjalan");
  const text = document.body.textContent!;
  for (const x of ["5 kali jalan", "1m 15s", "1h 01m", "10s", "Gagal (kode 7)", "Dihentikan", "Terputus", "Berhasil", "no such table", "Tidak mencetak apa pun"]) expect(text).toContain(x);
  fireEvent.click(screen.getByRole("button", { name: /^Gagal/ }));
  await waitFor(() => expect(document.querySelectorAll(".runs li")).toHaveLength(2));
});

it.each([["job", "Jalankan sekarang"], ["worker", "Mulai ulang worker"]] as const)("a %s from before the history says how to start it", async (kind, text) => {
  tasks = [{ ...base, recording: false, runs: [] }];
  render(<RunsDialog kind={kind} name="malam" onClose={() => {}} />);
  expect(await screen.findByText(new RegExp(text))).toBeTruthy();
  expect(document.body.textContent).not.toContain("Belum pernah jalan");
});

it("a group of processes shows each of them, in English too", async () => {
  setLang("en");
  tasks = [{ ...base, name: "q-1", runs: [run(1, "failed")] }, { ...base, name: "q-2", runs: [] }];
  render(<RunsDialog kind="worker" name="q" onClose={() => {}} />);
  expect(await screen.findByRole("heading", { name: "q-2" })).toBeTruthy();
  expect(document.body.textContent).toContain("5 starts");
  expect(document.body.textContent).not.toMatch(/dev\.runs|Gagal|Riwayat|kali/);
});
