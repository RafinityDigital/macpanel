// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

// Regresi halaman kelompok Kelola dan Gambaran. Tiap tes memakai halaman aslinya; hanya jaringan dan daftar job yang dipalsukan.
type Reply = unknown | ((url: string) => unknown);
let gets: Record<string, Reply> = {};
let posts: { url: string; body: any }[] = [];
let onPost: (url: string, body: any) => unknown = () => ({});
let jobDone: ((j: { status: string; output: string }) => void) | undefined;

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const hit = u in gets ? gets[u] : gets[u.split("?")[0]];
    const v = typeof hit === "function" ? await (hit as (u: string) => unknown)(u) : hit;
    if (v === undefined) throw new Error(`mock: ${u}`);
    if (v instanceof Error) throw v;
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return onPost(url, body);
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _l: string, done?: typeof jobDone) => void (jobDone = done),
}));

import { clearSharedPolls } from "../../sharedPoll";
import { setLang } from "../../i18n";
import { refreshAll } from "../../refresh";
import AlertMenu from "../alerts/AlertMenu";
import { AddSite } from "../sites/AddSite";
import { ConfigEditor } from "../sites/ConfigEditor";
import { Logs } from "../sites/Logs";
import DbConfig from "../../pages/DbConfig";
import Databases from "../../pages/Databases";
import Monitoring from "../../pages/Monitoring";
import Overview from "../../pages/Overview";
import RedisBrowser from "../../pages/RedisBrowser";
import Sites from "../../pages/Sites";
import Tasks from "../../pages/Tasks";
import Webhook from "../../pages/Webhook";
import { fromServices, fromTasks } from "../search/model";

const svc = (id: string, state: string, group = "Database") => ({ id, label: id, group, kind: "", version: "1", state, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: true });
const never = () => new Promise(() => {});
const type = (el: Element, value: string) => fireEvent.change(el, { target: { value } });

beforeEach(() => {
  gets = {};
  posts = [];
  onPost = () => ({});
  jobDone = undefined;
  clearSharedPolls();
  setLang("id");
});
afterEach(cleanup);

describe("Ringkasan", () => {
  it("daftar layanan gagal dibaca: tidak boleh menyatakan semuanya berjalan", async () => {
    gets = { "/api/services": new Error("mati") };
    render(<Overview />);
    await waitFor(() => expect(document.querySelector("h1.hero-title")).toBeTruthy());
    const h = document.querySelector("h1.hero-title")!;
    expect(h.textContent).not.toMatch(/berjalan/i);
    expect(h.textContent).toContain("belum terbaca");
  });
  it("jumlah situs yang gagal dibaca tidak ditulis sebagai 'belum ada situs'", async () => {
    gets = { "/api/services": { services: [] }, "/api/db": { databases: { mariadb: ["dev", "toko"], mysql: [], pgsql: ["dev"] }, system: ["dev"] } };
    render(<Overview />);
    const tile = async (h: string) => (await waitFor(() => document.querySelector(`a.qa-item[href="${h}"] .qa-st`)!)).textContent ?? "";
    await waitFor(async () => expect(await tile("#/database")).toMatch(/^1 /));
    expect(await tile("#/website")).not.toMatch(/belum ada/i);
  });
});

it("lonceng: peringatan gagal dibaca tidak diumumkan sebagai tidak ada peringatan", async () => {
  gets = { "/api/alerts": new Error("mati") };
  render(<AlertMenu />);
  await waitFor(() => expect(screen.getByRole("button").getAttribute("aria-label")).toContain("belum terbaca"));
});

it("Pantau: grafik CPU gagal dimuat tidak menghilangkan bagian perangkat keras dan jaringan", async () => {
  gets = {};
  render(<Monitoring />);
  await waitFor(() => expect(document.querySelectorAll("h2.card-title").length).toBeGreaterThan(1));
  expect(document.body.textContent).toContain("/api/hw");
});

describe("Situs", () => {
  it("database gagal setelah situs jadi: coba lagi hanya membuat database", async () => {
    gets = { "/api/php": { php: [{ version: "8.4", installed: true }] }, "/api/php/default": { default: "8.4", installed: ["8.4"] } };
    onPost = (u) => { if (u === "/api/db") throw new Error("mati"); return {}; };
    render(<AddSite onClose={() => {}} onDone={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Aplikasi di port" }));
    type(document.querySelectorAll("input")[0], "toko-baru");
    type(document.querySelectorAll("input")[1], "3000");
    const eng = [...document.querySelectorAll("select")].find((s) => [...s.options].some((o) => o.value === "mariadb"))!;
    type(eng, "mariadb");
    const form = document.querySelector("form")!;
    await act(async () => { fireEvent.submit(form); });
    await act(async () => { fireEvent.submit(form); });
    expect(posts.map((p) => p.url)).toEqual(["/api/sites", "/api/db", "/api/db"]);
  });
  it("pindah situs tidak membawa isian config situs lama", async () => {
    const conf = (n: string) => ({ content: `# ${n}`, sha: n, versions: [] });
    gets = {
      "/api/sites": { sites: [] }, "/api/php": { php: [] }, "/api/php/default": { default: "", installed: [] },
      "/api/sites/a/settings": { name: "a", kind: "template", model: null, system: false }, "/api/sites/b/settings": never,
      "/api/sites/a/config": conf("a"), "/api/sites/b/config": never,
    };
    const r = render(<Sites sub="a" />);
    await waitFor(() => expect(document.getElementById("tab-config")).toBeTruthy());
    fireEvent.click(document.getElementById("tab-config")!);
    await waitFor(() => expect((document.getElementById("conf-text") as HTMLTextAreaElement).value).toBe("# a"));
    r.rerender(<Sites sub="b" />);
    expect((document.getElementById("conf-text") as HTMLTextAreaElement | null)?.value ?? "").not.toBe("# a");
  });
  it("muat ulang tidak membuang editan config yang belum disimpan", async () => {
    gets = { "/api/sites/a/config": { content: "lama", sha: "1", versions: [] } };
    render(<ConfigEditor name="a" system={false} onSaved={() => {}} />);
    const ta = await waitFor(() => { const e = document.getElementById("conf-text") as HTMLTextAreaElement; expect(e.value).toBe("lama"); return e; });
    type(ta, "editan saya");
    gets["/api/sites/a/config"] = { content: "lama", sha: "1", versions: [] };
    await act(async () => { await refreshAll(); });
    expect((document.getElementById("conf-text") as HTMLTextAreaElement).value).toBe("editan saya");
  });
  it("log: baris akses tidak tampil di bawah pilihan log error", async () => {
    gets = { "/api/sites/a/logs": (u: string) => (u.includes("kind=access") ? { lines: ["BARIS-AKSES"], note: "" } : never()) };
    render(<Logs name="a" />);
    await screen.findByText(/BARIS-AKSES/);
    type(document.querySelector("select")!, "error");
    await waitFor(() => expect(screen.queryByText(/BARIS-AKSES/)).toBeNull());
  });
  it("webhook: nama cabang yang ditolak server tidak bisa dikirim", async () => {
    gets = { "/api/sites/a/hook": { configured: false } };
    render(<Webhook name="a" steps={[{ id: "git_pull", label: "x" }]} />);
    const inp = await waitFor(() => { const e = document.querySelector("input.mono")!; expect(e).toBeTruthy(); return e; });
    type(inp, "-rusak");
    expect((document.querySelector("button.btn-primary") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Database", () => {
  it("server mati dibedakan dari belum ada database", async () => {
    gets = { "/api/db": { databases: { mariadb: ["toko"], mysql: [], pgsql: [] }, system: ["dev"] }, "/api/db/sizes": { sizes: {} }, "/api/services": { services: [svc("mariadb", "running"), svc("mysql", "stopped"), svc("postgresql", "running")] } };
    render(<Databases />);
    expect(await screen.findByText("mysql tidak berjalan")).toBeTruthy();
  });
  it("simpan pengaturan gagal: isian tetap ada", async () => {
    gets = { "/api/dbcfg/mariadb": { keys: [{ key: "max_connections", value: "", live: "151", hint: "" }] } };
    onPost = () => ({ job: 1 });
    render(<DbConfig />);
    const inp = (await screen.findByLabelText("max_connections")) as HTMLInputElement;
    type(inp, "500");
    await act(async () => { fireEvent.submit(document.querySelector("form")!); });
    await act(async () => { jobDone?.({ status: "gagal", output: "ditolak" }); });
    expect((screen.getByLabelText("max_connections") as HTMLInputElement).value).toBe("500");
  });
  it("Redis: kunci db 0 tidak bisa dihapus dari db lain selama daftar barunya dimuat", async () => {
    gets = { "/api/redis/info": { dbsize: 1, used_memory: "1M", maxmemory: "0" }, "/api/redis/scan": (u: string) => (u.includes("db=0") ? { keys: [{ key: "sesi", type: "string", ttl: -1 }], more: false } : never()) };
    render(<RedisBrowser />);
    await screen.findByText("sesi", { selector: "p" });
    type(document.querySelector("select")!, "3");
    await waitFor(() => expect(screen.queryByText("sesi", { selector: "p" })).toBeNull());
  });
});

describe("Worker dan cron", () => {
  const task = (name: string) => ({ name, status: "jalan", pid: "1", exit: "0", schedule: "tiap 300s", cmd: "" });
  it("pindah tab: worker tidak tampil (dan tidak bisa dihapus) sebagai cron", async () => {
    gets = { "/api/laravel": { projects: [] }, "/api/tasks/worker": { tasks: [task("antrean")] }, "/api/tasks/job": never };
    render(<Tasks />);
    await screen.findByText("antrean", { selector: "td, th" });
    fireEvent.click(document.getElementById("tab-job")!);
    await waitFor(() => expect(screen.queryByText("antrean", { selector: "td, th" })).toBeNull());
  });
  it("mulai ulang terkunci selama permintaan berjalan dan statusnya diterjemahkan", async () => {
    setLang("en");
    gets = { "/api/laravel": { projects: [] }, "/api/tasks/worker": { tasks: [task("antrean")] } };
    onPost = never;
    render(<Tasks />);
    const row = (await screen.findByText("antrean", { selector: "td, th" })).closest("tr")!;
    expect(within(row).getByText("Running")).toBeTruthy();
    const btn = row.querySelector("button.btn-icon") as HTMLButtonElement;
    fireEvent.click(btn);
    await waitFor(() => expect(btn.disabled).toBe(true));
    fireEvent.click(btn);
    expect(posts).toHaveLength(1);
  });
});

it("pencarian: layanan membuka barisnya dan keterangannya mengikuti bahasa", () => {
  setLang("en");
  expect(fromServices([svc("nginx", "running", "Cache dan antrean")])[0]).toMatchObject({ hash: "#/aplikasi/nginx" });
  expect(fromServices([svc("nginx", "running", "Cache dan antrean")])[0].hint).not.toContain("antrean");
  expect(fromTasks("job", [{ name: "x", status: "terjadwal" }])[0].hint).toContain("Scheduled");
});
