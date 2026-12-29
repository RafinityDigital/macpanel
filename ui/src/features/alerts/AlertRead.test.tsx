// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { clearSharedPolls } from "../../sharedPoll";

const posts: { url: string; body: unknown }[] = [];
let alerts: { id: string; level: string; title: string; detail: string; link: string; read: boolean }[] = [];
let events: unknown[] = [];
vi.mock("../../api", () => ({
  get: async (u: string) => (u === "/api/alerts" ? { alerts: alerts.map((a) => ({ ...a })), at: 1, notify_code: "panel" } : { events: [...events] }),
  post: async (url: string, body: { id?: string }) => {
    posts.push({ url, body });
    if (url === "/api/alerts/read") alerts = alerts.map((a) => ({ ...a, read: a.read || !body.id || a.id === body.id }));
    if (url === "/api/alerts/history/clear") events = [];
    return { ok: true };
  },
  errText: String,
  fmtTime: (n: number) => `T${n}`,
}));
import AlertMenu from "./AlertMenu";
import { AsViewer } from "../../readonly.testkit";

const bell = () => document.querySelector(".proc-btn") as HTMLElement;
const panel = () => within(document.getElementById("alert-panel") as HTMLElement);
beforeEach(() => {
  setLang("id");
  clearSharedPolls();
  posts.length = 0;
  alerts = [{ id: "a", level: "bad", title: "Satu", detail: "", link: "#/", read: false }, { id: "b", level: "warn", title: "Dua", detail: "", link: "#/", read: false }];
  events = [{ id: 1, level: "warn", alert: { title: "Lama" }, at: 5, ended: 9 }];
});
afterEach(cleanup);

it("mark as read takes the alert out of the list; it waits under Already read", async () => {
  render(<AlertMenu />);
  await waitFor(() => expect(document.querySelector(".alert-badge")?.textContent).toBe("2"));
  fireEvent.click(bell());
  fireEvent.click(screen.getByRole("button", { name: "Tandai dibaca: Satu" }));
  await waitFor(() => expect(document.querySelector(".alert-badge")?.textContent).toBe("1"));
  expect(document.querySelector(".alert-badge")?.className).toContain("warn");
  expect(panel().queryByText("Satu")).toBeNull();
  expect(panel().getByText("Dua")).toBeTruthy();
  expect(screen.getAllByRole("tab").map((x) => x.textContent)).toEqual(["Semua 1", "Penting 0", "Perhatian 1"]);
  const seen = document.querySelector(".alert-seen") as HTMLDetailsElement;
  expect([seen.open, seen.querySelector("summary")?.textContent]).toEqual([false, "Sudah dibaca1"]);
  expect(within(seen).getByText("Satu")).toBeTruthy();
  expect(within(seen).queryByRole("button")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Tandai semua dibaca" }));
  await waitFor(() => expect(document.querySelector(".alert-badge")).toBeNull());
  expect(panel().getByText("Tidak ada peringatan baru")).toBeTruthy();
  expect(screen.queryByRole("tab")).toBeNull();
  expect(within(document.querySelector(".alert-seen") as HTMLElement).getByText("Dua")).toBeTruthy();
  expect(posts.map((p) => p.body)).toEqual([{ id: "a" }, { id: "" }]);
  expect(bell().getAttribute("aria-label")).toBe("2 peringatan, semua sudah dibaca");
});

it("opening the page of an alert does not hide it", async () => {
  render(<AlertMenu />);
  await waitFor(() => expect(document.querySelector(".alert-badge")?.textContent).toBe("2"));
  fireEvent.click(bell());
  fireEvent.click(panel().getByText("Satu"));
  expect(document.getElementById("alert-panel")).toBeNull();
  expect(posts).toEqual([]);
});

it("the history shows when an alert appeared and when it was resolved; clearing it needs a confirmation", async () => {
  render(<AlertMenu />);
  fireEvent.click(bell());
  fireEvent.click(screen.getByRole("button", { name: "Riwayat" }));
  await screen.findByText("T5 sampai T9");
  fireEvent.click(screen.getByRole("button", { name: "Kosongkan riwayat" }));
  expect(posts).toEqual([]);
  fireEvent.click(screen.getByRole("button", { name: "Ya, hapus" }));
  await screen.findByText("Belum ada riwayat");
});

it("a read-only account sees the clear button but cannot press it, and may mark alerts as read", async () => {
  render(<AsViewer><AlertMenu /></AsViewer>);
  await waitFor(() => expect(document.querySelector(".alert-badge")?.textContent).toBe("2"));
  fireEvent.click(bell());
  expect(screen.getAllByRole<HTMLButtonElement>("button", { name: /^Tandai/ }).every((b) => !b.disabled)).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Riwayat" }));
  await screen.findByText("Lama");
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>("button", { name: "Kosongkan riwayat" }).disabled).toBe(true));
});

it("history: an alert that is still active leads to its page, a resolved one does not", async () => {
  events = [
    { id: 2, level: "warn", alert: { id: "pkgs", title: "Paket", link: "#/pembaruan/celah" }, at: 7, ended: 0 },
    { id: 3, level: "bad", alert: { id: "site-toko", title: "Toko", link: "#/website" }, at: 6, ended: 0 },
    { id: 1, level: "warn", alert: { id: "x", title: "Lama", link: "#/backup" }, at: 5, ended: 9 },
  ];
  render(<AlertMenu />);
  fireEvent.click(bell());
  fireEvent.click(await screen.findByRole("button", { name: "Riwayat" }));
  const link = await screen.findByRole("link", { name: /Paket/ });
  expect(link.getAttribute("href")).toBe("#/pembaruan/celah");
  expect(screen.getByRole("link", { name: /Toko/ }).getAttribute("href")).toBe("#/website/toko");
  expect(screen.getByText("Lama").closest("a")).toBeNull();
  fireEvent.click(link);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});
