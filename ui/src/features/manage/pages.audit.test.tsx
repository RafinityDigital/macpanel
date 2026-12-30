// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async () => ({ output: "" }),
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import { setLang, t } from "../../i18n";
import { clearSharedPolls } from "../../sharedPoll";
import AlertMenu from "../alerts/AlertMenu";
import Apps from "../../pages/Apps";
import Databases from "../../pages/Databases";
import Overview from "../../pages/Overview";
import RedisBrowser from "../../pages/RedisBrowser";
import Webhook from "../../pages/Webhook";
import { Traffic } from "../sites/Traffic";

const svc = (id: string, state: string, optional = false) => ({ id, label: id, group: "Database", kind: "", version: "1", state, port: null, installed: state !== "not_installed", ctl: true, optional, desc: "", has_log: false });
const title = () => document.querySelector(".hero-title")?.textContent?.trim();

beforeEach(() => {
  gets = { "/api/alerts": { alerts: [], at: 1 }, "/api/system": { host: "mac-uji", os: "macOS 27", cores: 10, mem_total: 1, disk_total: 1, disk_free: 1, boot: 1, load: [1, 1, 1], cpu: 1, mem: 1, disk: 1, sample_at: 1, tailnet_ip: "", nets: [], top: [], backup: null } };
  clearSharedPolls();
  setLang("id");
});
afterEach(cleanup);

it("Overview: a site that is down shows in the heading even when all services are running, and View opens the bell", async () => {
  gets["/api/services"] = { services: [svc("nginx", "running")] };
  gets["/api/alerts"] = { alerts: [{ id: "site-toko", level: "bad", code: "site.down", args: { host: "toko.lab" }, title: "toko.lab mati", detail: "", link: "#/website" }], at: 1 };
  render(<><AlertMenu /><Overview /></>);
  await waitFor(() => expect(title()).toBe(t("ov.todo", { n: 1 })));
  expect(document.querySelector(".hero")!.textContent).not.toContain("toko.lab");
  fireEvent.click(screen.getByRole("button", { name: t("ov.todo.openAria") }));
  expect(document.querySelector("#alert-panel a")!.getAttribute("href")).toBe("#/website/toko");
  await waitFor(() => expect(document.activeElement?.className).toContain("alert-pop"));
});

it("Overview: small alerts stay in the bell, an important one that was read is one line", async () => {
  gets["/api/services"] = { services: [svc("nginx", "running")] };
  const x = { title: "Internet lambat", detail: "", link: "#/pantau" };
  gets["/api/alerts"] = { alerts: [{ ...x, id: "net-slow", level: "warn" }, { ...x, id: "disk", level: "bad", title: "Disk hampir penuh", read: true }], at: 1 };
  render(<Overview />);
  await waitFor(() => expect(title()).toBe(t("ov.allok")));
  await waitFor(() => expect(document.querySelector(".hero-more")!.textContent).toBe(t("ov.todo.read", { n: 1 })));
  expect(document.querySelector(".hero")!.textContent).not.toContain("Internet lambat");
  expect(screen.queryByRole("button", { name: t("ov.todo.openAria") })).toBeNull();
});

it("Overview: without installed services it does not claim that everything is running", async () => {
  gets["/api/services"] = { services: [svc("nginx", "not_installed")] };
  render(<Overview />);
  await waitFor(() => expect(title()).toBe(t("ov.nosvc")));
});

it("Apps: a service that cannot be installed from the panel says so, instead of a row without a button", async () => {
  gets["/api/services"] = { services: [svc("netdata", "not_installed"), svc("memcached", "not_installed", true)] };
  render(<Apps sub="" />);
  await waitFor(() => expect(document.getElementById("app-netdata")).toBeTruthy());
  expect(document.getElementById("app-netdata")!.textContent).toContain(t("apps.noInstall"));
  expect(document.getElementById("app-memcached")!.textContent).not.toContain(t("apps.noInstall"));
});

it("Apps: the remove dialog names the consequences specific to that app", async () => {
  gets["/api/services"] = { services: [svc("cloudflared", "running", true), svc("mailpit", "running", true)] };
  render(<Apps sub="" />);
  const remove = (id: string) => [...document.getElementById(`app-${id}`)!.querySelectorAll("button")].find((b) => b.textContent!.trim().startsWith(t("apps.remove")))!;
  await waitFor(() => expect(document.getElementById("app-cloudflared")).toBeTruthy());
  fireEvent.click(remove("cloudflared"));
  expect((await screen.findByRole("dialog")).textContent).toContain(t("apps.rm.cloudflared"));
  fireEvent.click(screen.getByRole("button", { name: t("common.cancel") }));
  fireEvent.click(remove("mailpit"));
  expect((await screen.findByRole("dialog")).textContent).not.toContain(t("apps.rm.cloudflared"));
});

it("Databases: the result of a dump sticks to the screen, can be closed, and the focus does not fall to <body>", async () => {
  gets["/api/services"] = { services: [svc("mysql", "running")] };
  gets["/api/db"] = { databases: { mariadb: [], mysql: ["toko"], pgsql: [] }, system: ["dev"] };
  gets["/api/db/sizes"] = { sizes: {} };
  render(<main id="main" tabIndex={-1}><Databases /></main>);
  const dump = await waitFor(() => screen.getAllByRole("button").find((b) => b.textContent!.trim().startsWith("Dump")) ?? Promise.reject(new Error("belum ada")));
  fireEvent.click(dump);
  const note = await waitFor(() => document.querySelector(".page-note") ?? Promise.reject(new Error("pesan belum tampil")));
  expect(note.textContent).toContain("toko");
  fireEvent.click(note.querySelector("button")!);
  expect(document.querySelector(".page-note")).toBeNull();
  expect(document.activeElement!.id).toBe("main");
});

it("Redis: memory uses the units and decimals of the panel", async () => {
  gets["/api/redis/info"] = { dbsize: 3, used_memory: "4.10M", maxmemory: "0B" };
  gets["/api/redis/scan"] = { keys: [], more: false };
  render(<RedisBrowser />);
  expect(await screen.findByText(/4,1 MB/)).toBeTruthy();
});

const traffic = { on: true, days: 7, first: 1, since: 1, detail_days: 30, views: 2, before: null, sites: [], recent: [], by: { from: [], country: [], browser: [], system: [], device: [], who: [], bot: [], status: [] }, requests: 5, visitors: 2, bytes: 10, e4: 0, e5: 1, avg_ms: 1200, blocked: 1, series: [{ t: new Date(2026, 11, 25).getTime() / 1000, req: 5, views: 2, e5: 1 }], pages: [{ path: "/orders/*", n: 5, views: 2, e5: 1, avg_ms: 20, max_ms: 40 }], slow: [], failing: [], ips: [{ ip: "", n: 1 }] };

it("Traffic: a site without visits shows an explanation, not headings without content", async () => {
  gets["/api/sites/toko/traffic"] = { ...traffic, first: 0, requests: 0, blocked: 0 };
  render(<Traffic name="toko" />);
  expect(await screen.findByText(t("dev.traffic.none"))).toBeTruthy();
  expect(screen.queryByText(t("dev.traffic.topPages"))).toBeNull();
});

it("Traffic: numbers and dates follow the UI language, and the refused requests lead to the WAF", async () => {
  gets["/api/sites/toko/traffic"] = traffic;
  render(<Traffic name="toko" />);
  expect(await screen.findByText(/^25 Des: Halaman dibuka 2, Permintaan lain 3$/)).toBeTruthy();
  expect(document.body.textContent).toContain("1.200 ms");
  expect(screen.getByText(t("waf.others"))).toBeTruthy();
  expect(screen.getByText(t("dev.traffic.openWaf")).getAttribute("href")).toBe("#/waf");
});

it("Overview: the disk and backup alerts link to the place where they can be fixed", async () => {
  gets["/api/services"] = { services: [svc("nginx", "running")] };
  gets["/api/system"] = { ...(gets["/api/system"] as object), disk: 91, backup: { at: 1, local_only: true } };
  render(<Overview />);
  await waitFor(() => expect([...document.querySelectorAll(".callout a")].map((a) => a.getAttribute("href"))).toEqual(["#/sistem/disk", "#/backup"]));
});

it("Redis: the delete dialog names the key and the consequences", async () => {
  gets["/api/redis/info"] = { dbsize: 1, used_memory: "1.00M", maxmemory: "0B" };
  gets["/api/redis/scan"] = { keys: [{ key: "sesi:abc", type: "hash", ttl: -1 }], more: false };
  render(<RedisBrowser />);
  fireEvent.click(await screen.findByRole("button", { name: /^Hapus/ }));
  const dialog = await screen.findByRole("dialog");
  expect(dialog.textContent).toContain("sesi:abc");
  expect(dialog.textContent).toContain(t("db.rd.delBody", { db: "0" }));
});

it("Webhook: steps are written with their name, not the internal id", async () => {
  gets["/api/sites/toko/hook"] = { configured: false };
  render(<Webhook name="toko" steps={[{ id: "git_pull", label: "Tarik perubahan terbaru" }]} />);
  await screen.findByText(t("ops.wh.enable"));
  expect(document.body.textContent).not.toContain("git_pull");
});
