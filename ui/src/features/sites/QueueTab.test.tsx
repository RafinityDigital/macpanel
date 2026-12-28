// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
let replies: Record<string, unknown>;
let posts: [string, unknown][];
let role = "admin";
vi.mock("../../api", () => ({
  get: async (u: string) => { const r = replies[u]; if (r instanceof Error) throw r; if (r === undefined) throw new Error(`no reply for ${u}`); return r; },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { job: 1 }; },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
  getRole: () => role,
}));

import { QueueTab, type QueueInfo } from "./QueueTab";

const base: QueueInfo = { connection: "database", driver: "database", failed: [], total: 0, waiting: 0, error: "", workers: ["toko-queue"], worker_state: "present", errors: [] };
const job = (id: string, name: string) => ({ id, job: `App\\Jobs\\${name}`, queue: "default", at: 5, why: "RuntimeException: SMTP down" });
const show = async (q: Partial<QueueInfo>) => {
  replies = { "/api/sites/toko/queue": { ...base, ...q } };
  render(<QueueTab name="toko" />);
  await screen.findByRole("heading", { name: "Error terakhir di log aplikasi" });
};
const text = () => document.body.textContent ?? "";

afterEach(cleanup);
beforeEach(() => {
  setLang("id");
  posts = [];
});

it("one job is tried again directly; all of them only after a warning about sending twice", async () => {
  await show({ failed: [job("5", "KirimInvoice"), job("6", "KirimEmail")], total: 2, waiting: 3 });
  expect(text()).toContain("KirimInvoice");
  expect(text()).toContain("SMTP down");
  expect(text()).toContain("3 job menunggu di antrean. Dikerjakan oleh worker toko-queue.");
  fireEvent.click(screen.getByRole("button", { name: /^Coba lagi\s*KirimInvoice$/ }));
  await waitFor(() => expect(posts).toEqual([["/api/sites/toko/queue", { action: "retry", ids: ["5"] }]]));
  await screen.findByText("Job dimasukkan lagi ke antrean.");
  fireEvent.click(screen.getByRole("button", { name: "Coba lagi semua" }));
  const dlg = within(screen.getByRole("dialog"));
  expect(dlg.getByText(/bisa mengirimnya dua kali/)).toBeTruthy();
  expect(posts).toHaveLength(1);
  fireEvent.click(dlg.getByRole("button", { name: "Coba lagi semua" }));
  await waitFor(() => expect(posts[1]).toEqual(["/api/sites/toko/queue", { action: "retry", ids: [] }]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("jobs without a worker, and a site that has no queue", async () => {
  await show({ workers: [], waiting: 1 });
  expect(text()).toContain("Belum ada worker");
  expect(text()).toContain("Tidak ada job gagal");
  cleanup();
  await show({ driver: "sync", error: "failed", waiting: 0 });
  expect(text()).toContain("QUEUE_CONNECTION=sync");
  expect(text()).not.toContain("failed_jobs");
});

it("a project that does not start says so, and its errors are still listed", async () => {
  await show({ error: "boot", errors: [{ level: "critical", text: "Class not found", n: 4, at: 8 }] });
  expect(text()).toContain("tidak bisa dijalankan");
  expect(text()).not.toContain("Tidak ada job gagal");
  expect(text()).toContain("4 kali, terakhir t8");
});
