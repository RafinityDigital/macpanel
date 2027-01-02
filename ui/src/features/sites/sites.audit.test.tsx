// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

type Reply = unknown | (() => unknown);
let gets: Record<string, Reply> = {};
let posts: { url: string; body: any }[] = [];
let onPost: (url: string) => unknown = () => ({});

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const hit = gets[u.split("?")[0]];
    const v = typeof hit === "function" ? await (hit as () => unknown)() : hit;
    if (v === undefined) throw new Error(`mock: ${u}`);
    if (v instanceof Error) throw v;
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return onPost(url);
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import { setLang, t } from "../../i18n";
import Sites from "../../pages/Sites";
import { SettingsForm } from "./SettingsForm";
import { SiteDetail } from "./SiteDetail";
import { SiteList } from "./SiteList";
import { SiteSummary } from "./SiteSummary";
import { Ssl } from "./Ssl";
import { ConfigEditor } from "./ConfigEditor";
import { EnvEditor } from "./EnvEditor";
import { health, type Model, type Site } from "./types";

const model: Model = { mode: "php", target: "/srv/www/toko/public", php: "8.4", preset: "laravel", rewrites: [], max_body_mb: 64, read_timeout_s: 60, force_https: true, gzip: true, allow_ips: ["100.64.0.3"] };
const site = (o: Partial<Site>): Site => ({ name: "toko", host: "toko.lab", mode: "php", target: "/srv/www/toko/public", php: "8.4", system: false, enabled: true, http: 200, ms: 9, ssl_days: 90, ...o });
const never = () => new Promise(() => {});
const type = (el: Element, value: string) => fireEvent.change(el, { target: { value } });
const php = { "/api/php": { php: [{ version: "8.4", installed: true }] }, "/api/php/default": { default: "8.4", installed: ["8.4"] } };

beforeEach(() => {
  gets = { ...php };
  posts = [];
  onPost = () => ({});
  setLang("id");
  location.hash = "";
});
afterEach(cleanup);

describe("IP limit", () => {
  it("a second IP can be typed: the new line after Enter does not disappear, and both are sent", async () => {
    render(<SettingsForm name="toko" kind="template" initial={model} system={false} section="akses" onSaved={() => {}} />);
    const box = screen.getByLabelText(t("dev.set.allowIps")) as HTMLTextAreaElement;
    type(box, "100.64.0.3\n");
    expect(box.value).toBe("100.64.0.3\n");
    type(box, "100.64.0.3\n100.64.0.4");
    await act(async () => { fireEvent.submit(document.querySelector("form")!); });
    expect(posts[0].body.allow_ips).toEqual(["100.64.0.3", "100.64.0.4"]);
  });
});

describe("unhealthy sites", () => {
  const open = async (o: Partial<Site>) => {
    gets["/api/sites"] = { sites: [site(o)] };
    render(<SiteSummary name="toko" />);
    await waitFor(() => expect(document.querySelector("dl.kv")).toBeTruthy()); // the card title already shows during loading, so it does not mean finished
    const p = document.querySelector(".site-help");
    return { text: p?.textContent ?? "", href: p?.querySelector("a")?.getAttribute("href") ?? null };
  };
  it.each([
    [{ http: 502 }, "PHP-FPM 8.4", "#/aplikasi/php-8.4"],
    [{ http: 502, mode: "apache", php: "8.3" }, "Apache", "#/aplikasi/httpd"],
    [{ http: 502, mode: "proxy", target: "3000", php: "" }, "127.0.0.1:3000", "#/tugas/worker"],
    [{ http: 0 }, "nginx", "#/aplikasi/nginx"],
    [{ http: 500 }, "storage/logs/laravel.log", null],
  ])("%o names the next step", async (o, words, href) => {
    const got = await open(o as Partial<Site>);
    expect(got.text).toContain(words);
    expect(got.href).toBe(href);
  });
  it.each([{ http: 200 }, { http: 302 }, { http: 401 }, { http: 0, enabled: false }])("%o shows nothing", async (o) => {
    expect((await open(o)).text).toBe("");
  });
});

describe("new site", () => {
  it("after creating it together with a database: the site page names the database and where its password is", async () => {
    gets["/api/sites"] = { sites: [site({})] };
    gets["/api/services"] = { services: [{ id: "mysql", label: "MySQL 8.4", state: "running", port: 3307, installed: true }] };
    gets["/api/sites/toko-saya/settings"] = { kind: "template", model, system: false };
    const view = render(<Sites sub="" />);
    fireEvent.click((await screen.findAllByRole("button", { name: t("dev.site.add") }))[0]);
    type(screen.getByLabelText(t("dev.col.name")), "toko-saya");
    type(screen.getByLabelText(t("dev.site.dbOpt")), "mysql");
    fireEvent.submit(document.querySelector("[role=dialog] form")!);
    await waitFor(() => expect(location.hash).toBe("#/website/toko-saya"));
    expect(posts.map((p) => [p.url, p.body.name])).toEqual([["/api/sites/new", "toko-saya"], ["/api/db", "toko_saya"]]);
    view.rerender(<Sites sub="toko-saya" />);
    const note = document.querySelector(".page-note")!;
    expect(note.textContent).toContain("toko_saya");
    expect(note.querySelector("a")!.getAttribute("href")).toBe("#/database");
    view.rerender(<Sites sub="lain" />);
    expect(document.querySelector(".page-note")).toBeNull();
  });
});

describe("site list", () => {
  it("new installation: only the panel's own site exists, so the first step is still offered", async () => {
    gets["/api/sites"] = { sites: [site({ name: "panel", host: "panel.lab", system: true, mode: "proxy", target: "9100" })] };
    render(<SiteList />);
    expect(await screen.findByText(t("empty.site.t"))).toBeTruthy();
    expect(document.querySelector("tbody .row-link")!.textContent).toBe("panel.lab");
    const box = document.querySelector('[data-empty="start"]') as HTMLElement;
    expect(within(box).getByRole("button", { name: t("dev.site.add") })).toBeTruthy();
    expect(within(box).getByRole("button", { name: t("dev.sl.quick") })).toBeTruthy();
  });
  it("has sites already: the invitation to get started does not show", async () => {
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteList />);
    await waitFor(() => expect(document.querySelector("tbody .row-link")?.textContent).toBe("toko.lab"));
    expect(screen.queryByText(t("empty.site.t"))).toBeNull();
  });
  it("a site with a password (401) is not a problem; 404 and 403 get a meaning", () => {
    expect(health(site({ http: 401 })).tone).toBe("mute");
    expect(health(site({ http: 404 }))).toEqual({ tone: "warn", text: t("dev.site.http404") });
    expect(health(site({ http: 403 }))).toEqual({ tone: "warn", text: t("dev.site.http403") });
  });
});

describe("site details", () => {
  const gone = () => { throw new Error(t("err.common.site_not_found")); };
  const pausedTabs = [t("dev.sd.tab.general"), t("dev.sd.tab.traffic"), t("apps.log")];
  const shownTabs = () => screen.getAllByRole("tab").map((x) => x.textContent);
  it("a paused site can be resumed and deleted from its own page", async () => {
    let on = false;
    gets["/api/sites/arsip/settings"] = () => ({ kind: "template", model, system: false, paused: !on });
    gets["/api/sites"] = () => ({ sites: [site({ name: "arsip", host: "arsip.lab", enabled: on, http: on ? 200 : 0 })] });
    onPost = (u) => { if (u.endsWith("/enable")) on = true; return {}; };
    render(<SiteDetail name="arsip" />);
    expect(await screen.findByText(t("dev.sd.pausedTitle"))).toBeTruthy();
    expect(shownTabs()).toEqual(pausedTabs);
    expect(screen.queryByRole("button", { name: t("dev.sd.clone") })).toBeNull(); // refused by the server, like saving a setting
    expect(screen.queryByRole("button", { name: t("common.save") })).toBeNull();
    expect(screen.queryByRole("link", { name: new RegExp(`^${t("dev.sd.open")}`) })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: t("dev.sd.rmHost", { host: "arsip.lab" }) }));
    type(await screen.findByPlaceholderText("arsip"), "arsip");
    await act(async () => { fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: t("dev.sd.rmSite") })); });
    expect(posts.at(-1)).toEqual({ url: "/api/sites/arsip/remove", body: { confirm: "arsip" } });
    fireEvent.click(screen.getByRole("button", { name: t("dev.sl.resume") }));
    await waitFor(() => expect(screen.getAllByRole("tab").length).toBeGreaterThan(5));
    expect(posts.at(-1)!.url).toBe("/api/sites/arsip/enable");
    const summary = () => screen.getByRole("heading", { name: t("dev.sd.summary") }).closest("section")!.textContent;
    await waitFor(() => expect(summary()).not.toContain(t("dev.site.paused")));
  });
  it("the log of a paused site opens, from its address and from its tab", async () => {
    gets["/api/sites/arsip/settings"] = { kind: "template", model, system: false, paused: true };
    gets["/api/sites"] = { sites: [site({ name: "arsip", host: "arsip.lab", enabled: false, http: 0 })] };
    gets["/api/sites/arsip/logs"] = { kind: "access", lines: ["203.0.113.7 GET /rusak"], kinds: [{ id: "access" }, { id: "error" }], file: "" };
    const view = render(<SiteDetail name="arsip" start="log" />);
    expect(await screen.findByText(/203\.0\.113\.7/)).toBeTruthy();
    await waitFor(() => expect(shownTabs()).toEqual(pausedTabs));
    expect(document.getElementById("tab-log")!.getAttribute("aria-selected")).toBe("true");
    view.unmount();
    render(<SiteDetail name="arsip" start="env" />); // an address of a tab that a paused site does not have
    expect(await screen.findByText(t("dev.sd.pausedTitle"))).toBeTruthy();
  });
  it("a site that really does not exist: no delete or resume button", async () => {
    gets["/api/sites/hantu/settings"] = gone;
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteDetail name="hantu" />);
    expect(await screen.findByText(t("dev.sd.goneTitle", { host: "hantu.lab" }))).toBeTruthy();
    expect(screen.queryByText(t("dev.sd.rmSite"))).toBeNull();
    expect(screen.queryByRole("button", { name: t("dev.sl.resume") })).toBeNull();
  });
  it("while the settings load, a system site never gets to offer delete and clone", async () => {
    gets["/api/sites/panel/settings"] = never;
    gets["/api/sites"] = never;
    render(<SiteDetail name="panel" />);
    expect(screen.queryByText(t("dev.sd.rmSite"))).toBeNull();
    expect(screen.queryByText(t("dev.sd.clone"))).toBeNull();
  });
  it("a site that only forwards says that it has no .env, without an error or a button that can never work", async () => {
    gets["/api/sites/toko/settings"] = { kind: "template", model: { ...model, mode: "proxy" }, system: false, folder: false };
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteDetail name="toko" start="env" />);
    expect(await screen.findByText(t("empty.env.t"))).toBeTruthy();
    expect(screen.queryByRole("button", { name: t("dev.env.open") })).toBeNull();
    expect(screen.queryByRole("button", { name: t("state.retry") })).toBeNull();
  });
  it("a system site without a folder has no .env tab, and an address to it opens the first tab", async () => {
    gets["/api/sites/db/settings"] = { kind: "custom", model: null, system: true, folder: false };
    gets["/api/sites"] = { sites: [site({ name: "db", system: true })] };
    render(<SiteDetail name="db" start="env" />);
    await waitFor(() => expect(document.getElementById("tab-env")).toBeNull());
    expect(document.getElementById("tab-umum")!.getAttribute("aria-selected")).toBe("true");
  });
  it("a panel that does not send whether there is a folder still offers .env", async () => {
    gets["/api/sites/toko/settings"] = { kind: "template", model, system: false };
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteDetail name="toko" start="env" />);
    expect(await screen.findByRole("button", { name: t("dev.env.open") })).toBeTruthy();
  });
  it("unsaved input is asked about before switching tabs", async () => {
    gets["/api/sites/toko/settings"] = { kind: "template", model, system: false };
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteDetail name="toko" />);
    const folder = await screen.findByLabelText(t("dev.site.folder"));
    fireEvent.click(document.getElementById("tab-domain")!);
    expect(document.getElementById("tab-domain")!.getAttribute("aria-selected")).toBe("true");
    fireEvent.click(document.getElementById("tab-umum")!);
    type(await screen.findByLabelText(t("dev.site.folder")), "/srv/www/lain/public");
    fireEvent.click(document.getElementById("tab-domain")!);
    expect(await screen.findByText(t("dev.sd.unsaved"))).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: t("dev.sd.stay") }));
    expect((screen.getByLabelText(t("dev.site.folder")) as HTMLInputElement).value).toBe("/srv/www/lain/public");
    fireEvent.click(document.getElementById("tab-domain")!);
    fireEvent.click(await screen.findByRole("button", { name: t("dev.sd.discard") }));
    expect(document.getElementById("tab-domain")!.getAttribute("aria-selected")).toBe("true");
    expect(folder).toBeTruthy();
  });
  it("after saving, switching tabs does not ask again", async () => {
    gets["/api/sites/toko/settings"] = { kind: "template", model, system: false };
    gets["/api/sites"] = { sites: [site({})] };
    render(<SiteDetail name="toko" />);
    type(await screen.findByLabelText(t("dev.site.folder")), "/srv/www/lain/public");
    fireEvent.submit(document.querySelector("form")!);
    await waitFor(() => expect(document.querySelector(".alert-ok")).toBeTruthy()); // the "Saved" message = saving is finished
    expect(posts[0]).toMatchObject({ url: "/api/sites/toko/settings", body: { target: "/srv/www/lain/public" } });
    fireEvent.click(document.getElementById("tab-domain")!);
    expect(screen.queryByText(t("dev.sd.unsaved"))).toBeNull();
    expect(document.getElementById("tab-domain")!.getAttribute("aria-selected")).toBe("true");
  });
});

it("config editor: restoring an old version does not discard unsaved editor content without asking", async () => {
  gets["/api/sites/toko/config"] = { content: "server {}", sha: "a", versions: [{ id: 7, at: 1, user: "admin", note: "" }] };
  render(<ConfigEditor name="toko" system={false} onSaved={() => {}} />);
  const box = await screen.findByLabelText(t("dev.conf.content"));
  await waitFor(() => expect((box as HTMLTextAreaElement).value).toBe("server {}"));
  type(box, "server { listen 443 ssl; }");
  const restore = screen.getByRole("button", { name: new RegExp(`^${t("dev.conf.restore")}`) });
  fireEvent.click(restore);
  expect(posts).toEqual([]);
  expect(await screen.findByText(t("dev.conf.restoreDirty", { id: 7 }))).toBeTruthy();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: t("dev.conf.restoreAnyway") })); });
  expect(posts).toEqual([{ url: "/api/sites/toko/restore", body: { id: 7 } }]);
});

it("SSL: a certificate without a list of names does not crash the page", async () => {
  gets["/api/sites/toko/ssl"] = { exists: true, host: "toko.lab", dns: null, issuer: "x", not_after: 1, days_left: 40, expired: false };
  render(<Ssl name="toko" />);
  expect(await screen.findByText("x")).toBeTruthy();
});

it(".env: Save is only enabled after a change, and Close turns into Discard changes", async () => {
  gets["/api/sites/toko/env"] = { content: "APP_ENV=local", exists: true, path: "/srv/www/toko/.env" };
  render(<EnvEditor name="toko" />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: t("dev.env.open") })); });
  const save = screen.getByRole("button", { name: t("common.save") }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  type(screen.getByLabelText(t("dev.env.content")), "APP_ENV=production");
  expect(save.disabled).toBe(false);
  expect(screen.getByRole("button", { name: t("dev.sd.discard") })).toBeTruthy();
});

it("the address follows the tab, so that a reload or a copied link opens the same one", async () => {
  gets = { ...php, "/api/sites": { sites: [site({})] }, "/api/sites/toko/settings": { kind: "template", model, system: false }, "/api/sites/toko/ssl": {} };
  history.replaceState(null, "", "#/website/toko/trafik");
  render(<Sites sub="toko" tab="umum" />);
  const steps = history.length;
  fireEvent.click(await screen.findByRole("tab", { name: "SSL" }));
  expect(location.hash).toBe("#/website/toko/ssl");
  expect(history.length).toBe(steps); // Back still leaves the site
  fireEvent.click(screen.getByRole("tab", { name: "Umum" }));
  expect(location.hash).toBe("#/website/toko");
});

it("two links on the traffic tab do not share a name while they lead to different pages", async () => {
  gets = { ...php, "/api/sites/toko/settings": { kind: "template", model, system: false }, "/api/sites/toko/traffic": { on: true, days: 7, first: 0, requests: 0, blocked: 0 } };
  render(<Sites sub="toko" tab="trafik" />);
  expect((await screen.findByRole("link", { name: "Analitik semua situs" })).getAttribute("href")).toBe("#/analitik");
  expect(screen.getByRole("link", { name: "Semua situs" }).getAttribute("href")).toBe("#/website");
});

it("a link to another tab of the site that is already open is followed, and unsaved input is asked about first", async () => {
  gets = { ...php, "/api/sites": { sites: [site({})] }, "/api/sites/toko/settings": { kind: "template", model, system: false }, "/api/sites/toko/ssl": {}, "/api/sites/toko/pages": { maint: false, note: "", html: {}, public: false, max: 65536, note_max: 300 } };
  history.replaceState(null, "", "#/website/toko");
  render(<Sites sub="toko" />);
  const link = async (to: string) => { history.replaceState(null, "", to); await act(async () => { dispatchEvent(new Event("hashchange")); }); };
  const on = () => screen.getByRole("tab", { selected: true }).textContent;
  fireEvent.click(await screen.findByRole("tab", { name: "SSL" }));
  await link("#/website/toko/halaman");
  expect(on()).toBe("Halaman");
  fireEvent.change(await screen.findByLabelText("Teks untuk pengunjung"), { target: { value: "Belum disimpan" } });
  await link("#/website/toko");
  expect(on()).toBe("Halaman");
  fireEvent.click(screen.getByRole("button", { name: "Tetap di sini" }));
  expect(location.hash).toBe("#/website/toko/halaman");
  await link("#/website/blog/ssl"); // another site: App opens it, this page keeps its hands off the address
  expect(location.hash).toBe("#/website/blog/ssl");
});

it("the summary follows a change that was just saved below it", async () => {
  let version = "8.4";
  gets = { ...php, "/api/sites": () => ({ sites: [site({ php: version })] }), "/api/sites/toko/settings": { kind: "template", model, system: false } };
  render(<Sites sub="toko" />);
  const shown = () => screen.getByRole("heading", { name: t("dev.sd.summary") }).closest("section")!.textContent;
  await waitFor(() => expect(shown()).toContain("8.4"));
  type(await screen.findByLabelText(/^Batas unggah/), "128");
  version = "8.3";
  await act(async () => { fireEvent.submit(document.querySelector("form")!); });
  await waitFor(() => expect(shown()).toContain("8.3"), { timeout: 2000 });
});
