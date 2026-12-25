// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

// Regressions of the pages in the Manage and Overview groups. Each test uses the real page; only the network and the job list are faked.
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
  it("the service list could not be read: must not claim that everything is running", async () => {
    gets = { "/api/services": new Error("mati") };
    render(<Overview />);
    await waitFor(() => expect(document.querySelector("h1.hero-title")).toBeTruthy());
    const h = document.querySelector("h1.hero-title")!;
    expect(h.textContent).not.toMatch(/berjalan/i);
    expect(h.textContent).toContain("belum terbaca");
  });
  it("a site count that could not be read is not written as 'no sites yet'", async () => {
    gets = { "/api/services": { services: [] }, "/api/db": { databases: { mariadb: ["dev", "toko"], mysql: [], pgsql: ["dev"] }, system: ["dev"] } };
    render(<Overview />);
    const tile = async (h: string) => (await waitFor(() => document.querySelector(`a.qa-item[href="${h}"] .qa-st`)!)).textContent ?? "";
    await waitFor(async () => expect(await tile("#/database")).toMatch(/^1 /));
    expect(await tile("#/website")).not.toMatch(/belum ada/i);
  });
});

it("bell: alerts that could not be read are not announced as no alerts", async () => {
  gets = { "/api/alerts": new Error("mati") };
  render(<AlertMenu />);
  await waitFor(() => expect(screen.getByRole("button").getAttribute("aria-label")).toContain("belum terbaca"));
});

it("Monitor: a CPU chart that fails to load does not remove the hardware and network sections", async () => {
  gets = {};
  render(<Monitoring />);
  await waitFor(() => expect(document.querySelectorAll("h2.card-title").length).toBeGreaterThan(1));
  expect(document.body.textContent).toContain("/api/hw");
});

describe("Sites", () => {
  it("the database fails after the site is done: trying again only creates the database", async () => {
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
  it("switching sites does not carry over the config input of the old site", async () => {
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
  it("a reload does not discard unsaved config edits", async () => {
    gets = { "/api/sites/a/config": { content: "lama", sha: "1", versions: [] } };
    render(<ConfigEditor name="a" system={false} onSaved={() => {}} />);
    const ta = await waitFor(() => { const e = document.getElementById("conf-text") as HTMLTextAreaElement; expect(e.value).toBe("lama"); return e; });
    type(ta, "editan saya");
    gets["/api/sites/a/config"] = { content: "lama", sha: "1", versions: [] };
    await act(async () => { await refreshAll(); });
    expect((document.getElementById("conf-text") as HTMLTextAreaElement).value).toBe("editan saya");
  });
  it("logs: access lines do not show under the error log choice", async () => {
    gets = { "/api/sites/a/logs": (u: string) => (u.includes("kind=access") ? { lines: ["BARIS-AKSES"], note: "" } : never()) };
    render(<Logs name="a" />);
    await screen.findByText(/BARIS-AKSES/);
    type(document.querySelector("select")!, "error");
    await waitFor(() => expect(screen.queryByText(/BARIS-AKSES/)).toBeNull());
  });
  it("webhook: a branch name that the server refuses cannot be sent", async () => {
    gets = { "/api/sites/a/hook": { configured: false } };
    render(<Webhook name="a" steps={[{ id: "git_pull", label: "x" }]} />);
    const inp = await waitFor(() => { const e = document.querySelector("input.mono")!; expect(e).toBeTruthy(); return e; });
    type(inp, "-rusak");
    expect((document.querySelector("button.btn-primary") as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("Database", () => {
  it("a stopped server is told apart from having no databases yet", async () => {
    gets = { "/api/db": { databases: { mariadb: ["toko"], mysql: [], pgsql: [] }, system: ["dev"] }, "/api/db/sizes": { sizes: {} }, "/api/services": { services: [svc("mariadb", "running"), svc("mysql", "stopped"), svc("postgresql", "running")] } };
    render(<Databases />);
    expect(await screen.findByText("mysql tidak berjalan")).toBeTruthy();
  });
  it("saving the settings fails: the input stays", async () => {
    gets = { "/api/dbcfg/mariadb": { keys: [{ key: "max_connections", value: "", live: "151", hint: "" }] } };
    onPost = () => ({ job: 1 });
    render(<DbConfig />);
    const inp = (await screen.findByLabelText("max_connections")) as HTMLInputElement;
    type(inp, "500");
    await act(async () => { fireEvent.submit(document.querySelector("form")!); });
    await act(async () => { jobDone?.({ status: "gagal", output: "ditolak" }); });
    expect((screen.getByLabelText("max_connections") as HTMLInputElement).value).toBe("500");
  });
  it("Redis: a key of db 0 cannot be deleted from another db while the new list is loading", async () => {
    gets = { "/api/redis/info": { dbsize: 1, used_memory: "1M", maxmemory: "0" }, "/api/redis/scan": (u: string) => (u.includes("db=0") ? { keys: [{ key: "sesi", type: "string", ttl: -1 }], more: false } : never()) };
    render(<RedisBrowser />);
    await screen.findByText("sesi", { selector: "p" });
    type(document.querySelector("select")!, "3");
    await waitFor(() => expect(screen.queryByText("sesi", { selector: "p" })).toBeNull());
  });
});

describe("Workers and cron", () => {
  const task = (name: string) => ({ name, status: "jalan", pid: "1", exit: "0", schedule: "tiap 300s", cmd: "" });
  it("switching tabs: a worker does not show (and cannot be deleted) as a cron job", async () => {
    gets = { "/api/laravel": { projects: [] }, "/api/tasks/worker": { tasks: [task("antrean")] }, "/api/tasks/job": never };
    render(<Tasks />);
    await screen.findByText("antrean", { selector: "td, th" });
    fireEvent.click(document.getElementById("tab-job")!);
    await waitFor(() => expect(screen.queryByText("antrean", { selector: "td, th" })).toBeNull());
  });
  it("restart is locked while the request is running, and the status is translated", async () => {
    setLang("en");
    gets = { "/api/laravel": { projects: [] }, "/api/tasks/worker": { tasks: [task("antrean")] } };
    onPost = never;
    render(<Tasks />);
    const row = (await screen.findByText("antrean", { selector: "td, th" })).closest("tr")!;
    expect(within(row).getByText("Running")).toBeTruthy();
    const btn = within(row).getByRole("button", { name: /^Restart/ }) as HTMLButtonElement;
    fireEvent.click(btn);
    await waitFor(() => expect(btn.disabled).toBe(true));
    fireEvent.click(btn);
    expect(posts).toHaveLength(1);
  });
});

it("search: a service opens its row and its description follows the language", () => {
  setLang("en");
  expect(fromServices([svc("nginx", "running", "Cache dan antrean")])[0]).toMatchObject({ hash: "#/aplikasi/nginx" });
  expect(fromServices([svc("nginx", "running", "Cache dan antrean")])[0].hint).not.toContain("antrean");
  expect(fromTasks("job", [{ name: "x", status: "terjadwal" }])[0].hint).toContain("scheduled");
});
