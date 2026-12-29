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
let done: (() => void) | undefined;
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), trackJob: (_: number, __: string, cb: () => void) => { done = cb; }, useTrackedJobs: () => [] }));

import DrillCard, { madeAt } from "./DrillCard";
import FoldersCard from "./FoldersCard";
import ReposCard, { onlyHere } from "./ReposCard";
import { AsViewer } from "../../readonly.testkit";

afterEach(cleanup);
beforeEach(() => {
  setLang("id");
  posts = [];
  role = "admin";
  done = undefined;
});
const text = () => document.body.textContent ?? "";

const part = (id: string, more: object = {}) => ({ id, ok: true, ...more });
const now = Math.floor(Date.now() / 1000);

it("restore test: says what was proven, what could not be tested, and why a part failed", async () => {
  replies = { "/api/restore/drill": { every: 7, running: false, last: { backup: "20260102-030405", at: now - 3600, secs: 16, ok: false, parts: [part("files", { n: 8 }), part("mysql", { ok: false, error: "ERROR 1064" }), part("pgsql", { n: 2, tables: 12, rows: 3456 }), part("secrets", { skip: "key" })] } } };
  render(<DrillCard readable />);
  await screen.findByText("Gagal", { selector: ".chip" });
  expect(text()).toContain(`Backup t${madeAt("20260102-030405")} tidak bisa dipulihkan utuh.`);
  expect(text()).toContain("ERROR 1064");
  expect(text()).toContain("2 database, 12 tabel, 3.456 baris");
  expect(text()).toContain("hanya bisa diuji dengan kunci age milik Anda");
});

it("restore test: a test that could not finish is not a damaged backup", async () => {
  setLang("en");
  replies = { "/api/restore/drill": { every: 7, running: false, halted: { backup: "20260103-030405", at: 5, why: "disk backup terlepas saat diuji" }, last: { backup: "20260102-030405", at: now, secs: 1, ok: true, parts: [] } } };
  render(<DrillCard readable />);
  await screen.findByText("Passed");
  expect(text()).toContain("the backup disk was disconnected during the test. This does not mean the backup is damaged");
});

it("restore test: runs, reads the result again, and the interval can be turned off", async () => {
  replies = { "/api/restore/drill": { every: 7, last: null, running: false } };
  render(<DrillCard readable />);
  await screen.findByText("Belum pernah diuji");
  fireEvent.click(screen.getByRole("button", { name: "Uji backup terbaru" }));
  await waitFor(() => expect(posts).toEqual([["/api/restore/drill", { name: "", lang: "id" }]]));
  await waitFor(() => expect(done).toBeTruthy());
  replies = { "/api/restore/drill": { every: 7, running: false, last: { backup: "20260102-030405", at: now, secs: 1, ok: true, parts: [] } } };
  done!();
  await screen.findByText("Lolos");
  fireEvent.change(screen.getByLabelText("Uji otomatis setelah backup"), { target: { value: "0" } });
  await waitFor(() => expect(posts[1]).toEqual(["/api/restore/drill/every", { days: 0 }]));
});

it("restore test: without a readable backup it cannot be started, and a viewer cannot press the button", async () => {
  replies = { "/api/restore/drill": { every: 0, last: null, running: false } };
  render(<DrillCard readable={false} />);
  expect((await screen.findByRole<HTMLButtonElement>("button", { name: "Uji backup terbaru" })).disabled).toBe(true);
  expect(text()).toContain("Perlu disk backup yang terpasang.");
  cleanup();
  role = "viewer";
  render(<AsViewer><DrillCard readable /></AsViewer>);
  expect((await screen.findByLabelText<HTMLSelectElement>("Uji otomatis setelah backup")).disabled).toBe(true);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Uji backup terbaru" }).disabled).toBe(true);
});

it("extra folders: names the cost, marks what is gone, and removes", async () => {
  replies = { "/api/backups/folders": { max: 20, folders: [{ path: "Documents/kerja", kb: 1048576, at: 1, state: "ok" }, { path: "Hilang", kb: 0, at: 0, state: "missing" }] } };
  render(<FoldersCard keep={7} />);
  await screen.findByText("~/Documents/kerja", { selector: ".up-name" });
  expect(text()).toContain("1,07 GB per backup, paling banyak 9,66 GB untuk 7 backup yang disimpan dan 2 backup sebelum pembaruan.");
  expect(text()).toContain("Tidak ikut");
  fireEvent.click(screen.getByRole("button", { name: /^Keluarkan\s*Hilang$/ }));
  await waitFor(() => expect(posts).toEqual([["/api/backups/folders", { path: "Hilang", action: "remove" }]]));
  expect(await screen.findByText(/Hilang tidak ikut lagi/)).toBeTruthy();
});

it("extra folders: the picker goes into a folder, says why one cannot be chosen, and adds", async () => {
  const at = (p: string) => `/api/backups/folders/browse?path=${encodeURIComponent(p)}`;
  replies = {
    "/api/backups/folders": { max: 20, folders: [] },
    [at("")]: { path: "", more: 0, folders: [{ name: "Developer", path: "Developer", why: "folder ini sudah ikut di setiap backup" }, { name: "Documents", path: "Documents", why: "" }] },
    [at("Documents")]: { path: "Documents", more: 0, folders: [{ name: "kerja", path: "Documents/kerja", why: "" }] },
  };
  setLang("en");
  render(<FoldersCard keep={7} />);
  fireEvent.click(await screen.findByRole("button", { name: "Add folder" }));
  const dlg = within(await screen.findByRole("dialog"));
  expect(await dlg.findByText("This folder is already in every backup")).toBeTruthy();
  expect(dlg.queryByRole("button", { name: /Choose\s*Developer/ })).toBeNull();
  fireEvent.click(dlg.getByRole("button", { name: /^Documents/ }));
  fireEvent.click(await dlg.findByRole("button", { name: /Choose\s*kerja/ }));
  await waitFor(() => expect(posts).toEqual([["/api/backups/folders", { path: "Documents/kerja", action: "add" }]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

const repo = (path: string, more: object = {}) => ({ path, remote: "github.com/a/b", branch: "main", commits: 0, oldest: 0, dirty: 0, stash: 0, sent: 0, unread: false, muted: false, ...more });

it("repositories: only those with something that exists nowhere else, the reminder can be turned off", async () => {
  replies = { "/api/repos": { at: 5, roots: ["~/Developer"], repos: [repo("~/Developer/bersih"), repo("~/Developer/nunggu", { commits: 4, oldest: now - 9 * 86400 - 60 }), repo("~/Developer/lokal", { remote: "", dirty: 1 })] } };
  render(<ReposCard />);
  await screen.findByText("~/Developer/nunggu", { selector: ".up-name" });
  expect(text()).toContain("4 commit belum terkirim, tertua 9 hari");
  expect(text()).toContain("Hanya di Mac ini");
  expect(text()).not.toContain("~/Developer/bersih");
  expect(text()).toContain("1 repo lain sudah terkirim semua.");
  expect(screen.getAllByRole("button", { name: /^Jangan ingatkan/ })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: /^Jangan ingatkan/ }));
  await waitFor(() => expect(posts).toEqual([["/api/repos/mute", { path: "~/Developer/nunggu", on: true }]]));
});

it("repositories: the first visit looks at once, and everything sent is good news", async () => {
  replies = { "/api/repos": { at: 0, repos: [], roots: [] }, "/api/repos?fresh=1": { at: 9, roots: ["~/Developer"], repos: [repo("~/Developer/a")] } };
  render(<ReposCard />);
  expect(await screen.findByText("Semua commit sudah terkirim")).toBeTruthy();
  expect(onlyHere(repo("x", { stash: 1 }))).toBe(true);
});
