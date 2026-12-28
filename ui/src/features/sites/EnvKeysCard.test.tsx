// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";
let reply: object;
let reads = 0;
vi.mock("../../api", () => ({ get: async () => { reads++; return reply; }, post: async () => ({}), errText: (e: unknown) => (e as Error).message }));

import EnvKeysCard from "./EnvKeysCard";

const none = { sample: ".env.example", exists: true, missing: [], empty: [], extra: [], twice: [] };
afterEach(cleanup);
beforeEach(() => { setLang("id"); reads = 0; });
const text = () => document.body.textContent ?? "";

it("lists what is missing and copies it as empty settings", async () => {
  const wrote = vi.fn(async () => {});
  Object.defineProperty(navigator, "clipboard", { value: { writeText: wrote }, configurable: true });
  reply = { ...none, missing: ["MAIL_HOST", "NEW_KEY"], extra: ["MINE"], twice: ["APP_URL"] };
  render(<EnvKeysCard name="toko" saved={0} />);
  await screen.findByText("MAIL_HOST");
  expect(text()).toContain("Tertulis lebih dari sekali");
  expect(text()).toContain("Hanya ada di .env");
  expect(text()).not.toContain("Ada tetapi kosong");
  fireEvent.click(screen.getByRole("button", { name: "Salin nama yang kurang" }));
  await waitFor(() => expect(wrote).toHaveBeenCalledWith("MAIL_HOST=\nNEW_KEY="));
});

it("complete, no example file, and no .env are three different answers", async () => {
  reply = none;
  const { rerender } = render(<EnvKeysCard name="toko" saved={0} />);
  await screen.findByText("Semua nama di contoh sudah ada di .env");
  reply = { ...none, sample: "" };
  rerender(<EnvKeysCard name="toko" saved={1} />); // saved: read again
  await screen.findByText("Proyek ini tidak punya contoh .env");
  expect(reads).toBe(2);
  reply = { ...none, exists: false, missing: ["A_KEY"] };
  rerender(<EnvKeysCard name="toko" saved={2} />);
  await screen.findByText(/Belum ada \.env, jadi semua pengaturan/);
});

it("does not call .env complete while a setting is empty", async () => {
  reply = { ...none, empty: ["AWS_BUCKET"] };
  render(<EnvKeysCard name="toko" saved={0} />);
  await screen.findByText("Semua nama di contoh sudah ada di .env");
  expect(text()).toContain("Ada tetapi kosong");
  expect(text()).not.toContain("lengkap");
});

it("asks nothing for a read-only account, which the server refuses", async () => {
  setRole("viewer");
  const { container } = render(<EnvKeysCard name="toko" saved={0} />);
  setRole("admin");
  expect(container.textContent).toBe("");
  expect(reads).toBe(0);
});
