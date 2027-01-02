// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { SecretsState } from "./SecretsCard";

const KEYS: { key: string; problem: string }[] = JSON.parse(readFileSync(join(__dirname, "../../../../internal/backup/testdata/recipients.json"), "utf8"));
const KEY = KEYS[0].key;
const PRIVATE = KEYS.find((k) => k.problem === "private")!.key;

const now = Math.floor(Date.now() / 1000);
const row = (name: string, files: string[] = []) => ({ name, at: now - 3600, size: 5e8, files: ["developer.tar.gz", "SHA256SUMS", ...files], loc: "/Volumes/Arsip", available: true });
let backups: ReturnType<typeof row>[];
let secrets: SecretsState | Error;
let posts: [string, unknown][];
let onPost: (u: string, b: unknown) => unknown;
let done: ((j: { status: string; output: string }) => void) | undefined;
let role = "admin";
let tracked: { status: string; action: string; label: string }[];
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (u === "/api/backups") return { backups, active: "/Volumes/Arsip", offsite: true };
    if (u === "/api/backups/folders") return { folders: [], max: 20 };
    if (u === "/api/restore/drill") return { every: 7, last: null, running: false };
    if (u === "/api/repos") return { at: 1, repos: [], roots: [] };
    if (u === "/api/backups/secrets") { if (secrets instanceof Error) throw secrets; return secrets; }
    if (u === "/api/backups/locations") return { active: "/Volumes/Arsip", locations: [] };
    if (u === "/api/backups/config") return { time: "03:00", keep: 7, days: 0, extra_days: 0, enabled: true, every_days: 1 };
    if (u === "/api/backups/extras") return { db: { count: 0, kb: 0, oldest: 0 }, restore: { count: 0, kb: 0, oldest: 0 }, retired: { kb: 0, note: "" } };
    return { keep: 1, days: 0, kept: 1, remove: [] };
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return onPost(u, b); },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
  getRole: () => role,
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), trackJob: (_: number, __: string, cb: typeof done) => { done = cb; }, useTrackedJobs: () => tracked }));

import { openTab, renderBackups, Routed } from "../../pages/backups.testkit";

const ON: SecretsState = { key: "age1ql3z7hjy54pw…mcac8p", ok: true, installed: true };
const card = () => screen.getByRole("heading", { name: "Rahasia di backup" }).closest("section") as HTMLElement;
/** The Latest backup card, on the Status tab. */
const last = async () => {
  await openTab("status");
  const c = () => screen.getByRole("heading", { name: "Backup terakhir" }).closest("section") as HTMLElement;
  await waitFor(() => expect(c().querySelector("dl")).not.toBeNull());
  return c();
};
const open = async (sub = "isi") => { renderBackups(sub); await waitFor(() => expect(card().querySelector(".chip")).not.toBeNull()); return card(); };
const field = () => within(card()).getByLabelText(/^Kunci publik/) as HTMLTextAreaElement;
const why = () => document.getElementById(field().getAttribute("aria-describedby")!)!.textContent;
const paste = (v: string) => fireEvent.change(field(), { target: { value: v } });
const btn = (name: string | RegExp, el: HTMLElement = card()) => within(el).getByRole("button", { name }) as HTMLButtonElement;

beforeEach(() => {
  setLang("id");
  role = "admin";
  backups = [row("a")];
  secrets = { key: "", ok: false, installed: true };
  posts = [];
  onPost = () => ({});
  done = undefined;
  tracked = [];
});
afterEach(cleanup);

describe("Secrets in backups card", () => {
  it("not set up: says what is at stake and how to create a key on another computer, and Latest backup links here", async () => {
    const c = await open();
    expect(within(c).getByText("Belum diatur").className).toContain("chip-warn");
    expect(c.textContent).toContain(".env");
    expect(c.textContent).toContain("age-keygen -o kunci-backup.txt");
    expect(c.textContent).toMatch(/komputer lain/i);
    expect((await last()).textContent).toContain("Tidak ikut, karena kunci enkripsinya belum diatur");
    expect(within(await last()).getByRole("link", { name: "Cara mengaturnya" }).getAttribute("href")).toBe("#/backup/rahasia");
  });

  it("a pasted private key is never sent, does not stay on the page, and the reason is given", async () => {
    await open();
    paste(`# public key: ${KEY}\n${PRIVATE}`);
    expect(field().value).toBe("");
    expect(document.body.innerHTML).not.toContain(PRIVATE.slice(0, 24));
    expect(why()).toMatch(/kunci privat/i);
    fireEvent.submit(field().closest("form")!);
    expect(posts).toEqual([]);
    paste(KEY); // pasting the right one clears the message
    expect([field().getAttribute("aria-invalid"), why()]).toEqual(["false", expect.stringMatching(/^Diawali age1/)]);
  });

  it("a damaged key is refused in the browser with a way to fix it; a good key is sent without the words in front of it", async () => {
    await open();
    paste(KEY.slice(0, -1));
    fireEvent.submit(field().closest("form")!);
    expect(why()).toMatch(/salin lagi/i);
    expect(field().getAttribute("aria-invalid")).toBe("true");
    paste("ssh-ed25519 AAAA");
    fireEvent.submit(field().closest("form")!);
    expect(why()).toContain("age1");
    expect(posts).toEqual([]);
    onPost = () => { secrets = ON; return {}; };
    paste(`Public key: ${KEY}\n`);
    fireEvent.click(btn("Simpan kunci"));
    await waitFor(() => expect(within(card()).getByText("Aktif").className).toContain("chip-ok"));
    expect(posts).toEqual([["/api/backups/secrets", { recipient: KEY }]]);
    expect(card().textContent).toContain(ON.key);
  });

  it("refused by the server: the input stays so it can be sent again", async () => {
    await open();
    onPost = () => { throw new Error("DITOLAK"); };
    paste(KEY);
    fireEvent.click(btn("Simpan kunci"));
    expect((await within(card()).findByRole("alert")).textContent).toBe("DITOLAK");
    expect(field().value).toBe(KEY);
    expect(btn("Simpan kunci").disabled).toBe(false);
  });

  it("active, but the existing backup was made without secrets: offers a backup now, until one includes them", async () => {
    secrets = ON;
    await open();
    expect(card().textContent).toMatch(/tetap tanpa \.env/);
    expect((await last()).textContent).not.toContain("belum diatur");
    onPost = () => ({ job: 7 });
    await openTab("isi");
    fireEvent.click(btn("Jalankan backup sekarang"));
    await waitFor(() => expect(posts).toEqual([["/api/backups/run", {}]]));
    expect(btn("Berjalan…").disabled).toBe(true);
    backups = [row("b", ["secrets.tar.gz.age"]), row("a")];
    await act(async () => done!({ status: "ok", output: "" }));
    await waitFor(() => expect(within(card()).queryByRole("button", { name: /backup sekarang|Berjalan/ })).toBeNull());
    expect((await last()).textContent).toContain("Ikut, dalam arsip terenkripsi");
  });

  it("changing the key: old backups still need the old key, then a backup with the new key is offered", async () => {
    secrets = ON;
    backups = [row("a", ["secrets.tar.gz.age"])];
    await open();
    expect(within(card()).queryByLabelText(/^Kunci publik/)).toBeNull();
    fireEvent.click(btn("Ganti kunci"));
    expect(card().textContent).toMatch(/kunci lama/);
    expect(within(card()).getByLabelText("Kunci publik baru")).toBeTruthy(); // the "Kunci publik" row above it is the current key
    fireEvent.click(btn("Batal"));
    expect(within(card()).queryByLabelText(/^Kunci publik/)).toBeNull();
    fireEvent.click(btn("Ganti kunci"));
    expect(field().value).toBe("");
    paste(KEY);
    fireEvent.click(btn("Simpan kunci"));
    await waitFor(() => expect(btn("Jalankan backup sekarang")).toBeTruthy());
    expect(posts).toEqual([["/api/backups/secrets", { recipient: KEY }]]);
  });

  it("turning it off asks for confirmation and names the effect; cancelled = nothing is sent", async () => {
    secrets = ON;
    await open();
    fireEvent.click(btn("Matikan"));
    let d = screen.getByRole("dialog");
    expect(d.textContent).toMatch(/\.env/);
    fireEvent.click(btn("Batal", d));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toEqual([]);
    fireEvent.click(btn("Matikan"));
    d = screen.getByRole("dialog");
    onPost = () => { throw new Error("GAGAL"); };
    fireEvent.click(btn("Matikan", d));
    expect((await within(d).findByRole("alert")).textContent).toBe("GAGAL");
    onPost = () => { secrets = { key: "", ok: false, installed: true }; return {}; };
    fireEvent.click(btn("Matikan", d));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts.at(-1)).toEqual(["/api/backups/secrets", { recipient: "" }]);
    await waitFor(() => expect(within(card()).getByText("Belum diatur")).toBeTruthy());
  });

  it("age program missing: never called active, can be installed from here, and a failure says why", async () => {
    secrets = { ...ON, installed: false };
    await open();
    expect(card().querySelector(".chip-ok")).toBeNull();
    expect((await last()).textContent).toContain("program age belum terpasang");
    await openTab("isi");
    expect(within(card()).queryByRole("button", { name: /backup sekarang/ })).toBeNull(); // a backup now would not include the secrets either
    onPost = () => ({ job: 3 });
    fireEvent.click(btn("Pasang age"));
    await waitFor(() => expect(posts).toEqual([["/api/backups/secrets/install", {}]]));
    expect(btn("Memasang…").disabled).toBe(true);
    await act(async () => done!({ status: "gagal", output: "==> Fetching\nlab: brew install gagal\n" }));
    expect(within(card()).getByRole("alert").textContent).toMatch(/^\S.*gagal.*\. Log lengkapnya ada di Pekerjaan\.$/);
    expect(btn("Pasang age").disabled).toBe(false);
    fireEvent.click(btn("Pasang age"));
    await waitFor(() => expect(posts.length).toBe(2));
    secrets = ON;
    await act(async () => done!({ status: "ok", output: "OK: age terpasang" }));
    await waitFor(() => expect(within(card()).getByText("Aktif")).toBeTruthy());
  });

  it("an install started before this page was opened: cannot be started twice, and its end shows up here", async () => {
    secrets = { ...ON, installed: false };
    tracked = [{ status: "berjalan", action: "backup_secrets_tool age", label: "x" }];
    const view = renderBackups("isi");
    await waitFor(() => expect(btn("Memasang…").disabled).toBe(true));
    secrets = ON;
    tracked = [{ ...tracked[0], status: "ok" }];
    view.rerender(<Routed />);
    await waitFor(() => expect(within(card()).getByText("Aktif")).toBeTruthy());
  });

  it("the link in Latest backup lands on this card, also when it is pressed a second time", async () => {
    const seen: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) { seen.push(this.id); };
    await open();
    expect(seen).toEqual([]);
    for (const times of [1, 2]) {
      fireEvent.click(within(await last()).getByRole("link", { name: "Cara mengaturnya" }));
      await waitFor(() => expect(card().querySelector(".chip")).not.toBeNull());
      expect(new Set(seen)).toEqual(new Set(["bk-rahasia"]));
      expect(seen.length).toBeGreaterThanOrEqual(times);
    }
    delete (Element.prototype as Partial<Element>).scrollIntoView;
  });

  it("a damaged stored key is not 'active': the paste field is open right away", async () => {
    secrets = { ...ON, ok: false };
    await open();
    expect(within(card()).getByText("Kunci rusak").className).toContain("chip-bad");
    expect(field()).toBeTruthy();
    expect((await last()).textContent).toContain("rusak");
  });

  it("the state could not be read: says so instead of 'not set up'", async () => {
    secrets = new Error("PUTUS");
    renderBackups("isi");
    await waitFor(() => expect(card().textContent).toContain("PUTUS"));
    expect(card().textContent).not.toContain("Belum diatur");
    expect((await last()).textContent).not.toContain("belum diatur");
  });

  it("a read-only account sees the state but cannot change it", async () => {
    role = "viewer";
    const c = await open();
    expect(field().disabled).toBe(true);
    expect(btn("Simpan kunci").disabled).toBe(true);
    expect(c.textContent).toContain("hanya-baca");
    cleanup();
    secrets = ON;
    await open();
    for (const name of ["Ganti kunci", "Matikan", "Jalankan backup sekarang"]) expect(btn(name).disabled).toBe(true);
  });

  it("English leaves no raw keys or Indonesian behind", async () => {
    setLang("en");
    for (const s of [{ key: "", ok: false, installed: true }, ON, { ...ON, installed: false }, { ...ON, ok: false }]) {
      secrets = s;
      renderBackups("isi");
      const c = (await screen.findByRole("heading", { name: "Secrets in backups" })).closest("section")!;
      await waitFor(() => expect(c.querySelector(".chip")).not.toBeNull());
      expect(c.textContent).not.toMatch(/ops\.|kunci|cadangan/);
      cleanup();
    }
  });
});
