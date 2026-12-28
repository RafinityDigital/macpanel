// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
let state: Record<string, unknown>;
let posts: [string, unknown][];
let wait: Promise<void> | null = null; // a slow server
vi.mock("../../api", () => ({
  get: async (u: string) => (u.endsWith("preview=1") ? { ...state, title: "MacPanel: ringkasan mingguan", body: "Tidak ada peringatan.\nDisk: sisa 88 dari 245 GB." } : (wait ? wait.then(() => state) : state)),
  post: async (u: string, b: object) => { posts.push([u, b]); if (u.endsWith("/send")) return { ok: false, error: "terlalu banyak pesan dalam satu jam" }; state = { ...state, ...b }; return state; },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
}));

import WeeklyCard from "./WeeklyCard";

afterEach(cleanup);
beforeEach(() => {
  setLang("id");
  posts = [];
  wait = null;
  state = { on: false, day: 1, hour: 8, sent: 0, channel: true };
});
const text = () => document.body.textContent ?? "";

it("turns on, changes the day, and keeps the other settings", async () => {
  render(<WeeklyCard />);
  fireEvent.click(await screen.findByRole("switch", { name: "Ringkasan mingguan" }));
  await screen.findByText("Ringkasan mingguan aktif.");
  await waitFor(() => expect(screen.getByRole("switch").getAttribute("aria-checked")).toBe("true"));
  fireEvent.change(screen.getByLabelText("Hari"), { target: { value: "0" } });
  await waitFor(() => expect(posts).toEqual([["/api/notify/weekly", { on: true, day: 1, hour: 8 }], ["/api/notify/weekly", { on: true, day: 0, hour: 8 }]]));
  expect(text()).not.toContain("Terakhir dikirim");
});

it("without a channel it cannot be turned on or sent, and says what is needed", async () => {
  state = { ...state, channel: false };
  render(<WeeklyCard />);
  expect((await screen.findByRole<HTMLButtonElement>("switch")).disabled).toBe(true);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Kirim sekarang" }).disabled).toBe(true);
  expect(text()).toContain("Nyalakan ntfy atau Telegram di atas dulu");
});

it("shows the message before anything is sent, and a failure with its reason", async () => {
  render(<WeeklyCard />);
  fireEvent.click(await screen.findByRole("button", { name: "Lihat contoh" }));
  await screen.findByText("Disk: sisa 88 dari 245 GB.");
  expect(posts).toEqual([]);
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Kirim sekarang" }).disabled).toBe(false));
  fireEvent.click(screen.getByRole("button", { name: "Kirim sekarang" }));
  await screen.findByText(/terlalu banyak pesan dalam satu jam/i);
});

it("a second change right after the first one does not put the first one back", async () => {
  render(<WeeklyCard />);
  const day = await screen.findByLabelText<HTMLSelectElement>("Hari");
  let go = () => {};
  wait = new Promise((r) => { go = r; });
  fireEvent.change(day, { target: { value: "5" } });
  await screen.findByText("Tersimpan.");
  const hour = screen.getByLabelText<HTMLSelectElement>("Jam");
  if (!hour.disabled) fireEvent.change(hour, { target: { value: "20" } }); // what a fast hand does
  go();
  await waitFor(() => expect(hour.disabled).toBe(false));
  fireEvent.change(hour, { target: { value: "20" } });
  await waitFor(() => expect(posts.at(-1)).toEqual(["/api/notify/weekly", { on: false, day: 5, hour: 20 }]));
  expect(posts.every(([, b]) => (b as { day: number }).day === 5)).toBe(true);
});
