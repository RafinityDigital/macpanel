// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let refuse = "";
let jobDone: ((j: { status: string; output: string }) => void) | undefined;

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    asked.push(u);
    const v = gets[u];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async (url: string, body: unknown) => {
    if (refuse) throw new Error(refuse);
    posts.push({ url, body });
    return { job: 1 };
  },
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _l: string, done?: typeof jobDone) => void (jobDone = done),
}));

import { setLang, t } from "../../i18n";
import type { ServiceInfo } from "../../data";
import { setRole } from "../../role";
import { clearSharedPolls } from "../../sharedPoll";
import Databases from "../../pages/Databases";
import { SlowQueries } from "./SlowQueries";
import { shorten, took, type SlowList, type SlowQuery } from "./slow";

const svc = (id: string, state: ServiceInfo["state"]): ServiceInfo => ({ id, label: id, group: "Database", kind: "", version: "1", state, port: 1, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: true });
const only = (id: string) => ["mariadb", "mysql", "postgresql"].map((s) => svc(s, s === id ? "running" : "not_installed"));
const list = (o: Partial<SlowList>): SlowList => ({ engine: "mariadb", state: "on", why: "", counts: "slow", threshold: 0.5, restart: false, sites: [], can_on: false, can_off: false, can_clear: false, since: null, cut: false, more: 0, items: [], ...o });
const query = (o: Partial<SlowQuery>): SlowQuery => ({ db: "toko", text: "SELECT * FROM `orders` WHERE `email` = ?", hidden: false, count: 1240, total_ms: 185_000, avg_ms: 149.2, max_ms: 2310, rows_read: 24_800_000, bytes_read: null, last: 1798538644, hint: "scan", ...o });
const show = (d: SlowList) => {
  gets[`/api/db/${d.engine}/slow`] = d;
  return render(<SlowQueries svcs={only({ mariadb: "mariadb", mysql: "mysql", pgsql: "postgresql" }[d.engine])} />);
};
const button = (k: string) => screen.findByRole("button", { name: t(k) });

beforeEach(() => { gets = {}; asked = []; posts = []; refuse = ""; jobDone = undefined; setLang("id"); setRole("admin"); clearSharedPolls(); });
afterEach(() => { cleanup(); setRole("admin"); });

describe("the list of slow queries", () => {
  it("shows for each query its database, times, rows read and advice", async () => {
    show(list({ since: 1798530000, more: 3, cut: true, items: [query({}), query({ db: "blog", text: "UPDATE t SET a = ?", hint: "", last: null, rows_read: 5 })] }));
    const rows = (await screen.findAllByRole("row")).slice(1);
    expect(rows).toHaveLength(2);
    for (const s of ["SELECT * FROM `orders` WHERE `email` = ?", "Database toko", "3m 05s", "1.240", "149 ms", "2,3 s", "24.800.000", t("db.slow.hint")]) expect(rows[0].textContent).toContain(s);
    expect(rows[1].textContent).not.toContain(t("db.slow.hint"));
    expect(screen.getAllByText(t("db.slow.hint.scan"))).toHaveLength(1);
    expect(document.body.textContent).toContain(t("db.slow.more", { n: 3 }));
    expect(document.body.textContent).toContain(t("db.slow.cut"));
    expect(document.body.textContent).toContain(t("db.slow.masked"));
  });

  it("a text that could not be masked says so, and PostgreSQL shows data instead of rows", async () => {
    show(list({ engine: "pgsql", counts: "all", items: [query({ text: "", hidden: true, hint: "", rows_read: null, last: null, bytes_read: 1_531_904 })] }));
    const row = (await screen.findAllByRole("row"))[1];
    expect(row.textContent).toContain(t("db.slow.hidden"));
    expect(row.textContent).toMatch(/1[.,]53 MB/);
    expect(screen.queryByText(t("db.slow.col.last"))).toBeNull();
    expect(screen.queryByText(t("db.slow.col.rows"))).toBeNull();
  });

  it("a long query opens and closes", async () => {
    const text = `SELECT ${"kolom, ".repeat(60)}akhir FROM t`;
    show(list({ items: [query({ text })] }));
    const more = await button("db.slow.whole");
    expect(document.querySelector("code")!.textContent).toBe(shorten(text));
    fireEvent.click(more);
    expect(document.querySelector("code")!.textContent).toBe(text);
    fireEvent.click(await button("db.slow.less"));
    expect(document.querySelector("code")!.textContent).toBe(shorten(text));
  });

  it("writes times in units that can be read at a glance", () => {
    expect([0.42, 8.44, 430.4, 12_430, 185_000].map(took)).toEqual(["0,4 ms", "8,4 ms", "430 ms", "12,4 s", "3m 05s"]);
  });
});

describe("every state says what is going on", () => {
  const cases: [string, Partial<SlowList>, string, string | null][] = [
    ["stopped", { state: "down" }, "manage.db.down.t", "manage.db.openApps"],
    ["no program", { state: "missing" }, "manage.db.missing.t", "manage.db.openApps"],
    ["not recorded", { state: "off", can_on: true }, "db.slow.off.t", "db.slow.on"],
    ["not recorded, restart", { engine: "pgsql", state: "off", can_on: true, restart: true }, "db.slow.off.t", "db.slow.on"],
    ["turned off by the owner", { engine: "mysql", state: "off", why: "own", restart: true }, "db.slow.own.t", null],
    ["nothing slow yet", {}, "db.slow.none.t", null],
    ["no login", { state: "denied", why: "login" }, "db.slow.login.t", null],
    ["no rights", { state: "denied", why: "rights" }, "db.slow.rights.t", null],
    ["no rights in PostgreSQL", { engine: "pgsql", state: "denied", why: "rights" }, "db.slow.rights.t", "db.slow.grant"],
    ["log not readable", { state: "denied", why: "file" }, "db.slow.file.t", null],
    ["too old", { engine: "pgsql", state: "unsupported" }, "db.slow.old.t", null],
  ];
  it.each(cases)("%s", async (_, o, title, act) => {
    const d = list(o);
    show(d);
    const name = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL" }[d.engine];
    expect(await screen.findByText(t(title, { engine: name }))).toBeTruthy();
    const acts = [...document.querySelectorAll(".es-act .btn")].map((e) => e.textContent!.trim());
    expect(acts).toEqual(act ? [t(act)] : []);
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("recorded before, off now: the list stays and says so", async () => {
    show(list({ state: "off", can_on: true, can_clear: true, items: [query({})] }));
    expect(await screen.findByText(t("db.slow.stopped"))).toBeTruthy();
    expect(await button("db.slow.on")).toBeTruthy();
    expect(screen.queryByRole("button", { name: t("db.slow.off") })).toBeNull();
  });
});

it("the tabs of the engines have the icon of a database, not the dot of an unknown tab", async () => {
  gets["/api/db/mariadb/slow"] = list({});
  render(<SlowQueries svcs={["mariadb", "mysql", "postgresql"].map((s) => svc(s, "running"))} />);
  expect((await screen.findAllByRole("tab")).map((e) => e.querySelectorAll("svg.lucide-database").length)).toEqual([1, 1, 1]);
});

describe("nothing changes without a press", () => {
  it("opening the page only reads", async () => {
    show(list({ state: "off", can_on: true }));
    await button("db.slow.on");
    expect(posts).toEqual([]);
    expect(asked).toEqual(["/api/db/mariadb/slow"]);
  });

  it("without a restart the button is enough, and the list is read again afterwards", async () => {
    show(list({ state: "off", can_on: true }));
    fireEvent.click(await button("db.slow.on"));
    await waitFor(() => expect(posts).toEqual([{ url: "/api/db/mariadb/slow", body: { action: "on", confirm: "mariadb" } }]));
    expect(((await button("db.slow.on")) as HTMLButtonElement).disabled).toBe(true);
    gets["/api/db/mariadb/slow"] = list({ can_off: true });
    await act(async () => jobDone?.({ status: "ok", output: "" }));
    expect(await screen.findByText(t("db.slow.none.t"))).toBeTruthy();
    expect(screen.getByText(t("db.slow.done.on", { engine: "MariaDB" }))).toBeTruthy();
  });

  it("with a restart the dialog names the sites first, and wants the name of the engine", async () => {
    show(list({ engine: "pgsql", state: "off", can_on: true, restart: true, sites: ["blog", "toko"] }));
    fireEvent.click(await button("db.slow.on"));
    const dlg = await screen.findByRole("dialog");
    expect(posts).toEqual([]);
    for (const s of ["blog", "toko", t("db.slow.restart", { engine: "PostgreSQL" })]) expect(dlg.textContent).toContain(s);
    const go = within(dlg).getByRole("button", { name: t("db.slow.on") }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "pgsql" } });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ url: "/api/db/pgsql/slow", body: { action: "on", confirm: "pgsql" } }]));
  });

  it("emptying asks first, and a refusal is shown in the dialog", async () => {
    show(list({ can_off: true, can_clear: true, items: [query({})] }));
    fireEvent.click(await button("db.slow.clear"));
    const dlg = await screen.findByRole("dialog");
    expect(dlg.textContent).toContain(t("db.slow.clearBody", { engine: "MariaDB" }));
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "mariadb" } });
    refuse = "DITOLAK";
    fireEvent.click(within(dlg).getByRole("button", { name: t("db.slow.clear") }));
    expect(await within(dlg).findByText("DITOLAK")).toBeTruthy();
    expect(posts).toEqual([]);
  });

  it("a failed job says why", async () => {
    show(list({ can_off: true }));
    fireEvent.click(await button("db.slow.off"));
    await waitFor(() => expect(jobDone).toBeTruthy());
    await act(async () => jobDone?.({ status: "gagal", output: "macpanel: MariaDB sedang mati. Nyalakan dulu, lalu ulangi" }));
    expect(await screen.findByText(/MariaDB sedang mati/)).toBeTruthy();
  });
});

it("the permission is given only after saying what it means", async () => {
  show(list({ engine: "pgsql", state: "denied", why: "rights" }));
  fireEvent.click(await button("db.slow.grant"));
  const d = within(await screen.findByRole("dialog"));
  expect(d.getByText(t("db.slow.grantBody", { engine: "PostgreSQL" }))).toBeTruthy();
  const go = d.getByRole<HTMLButtonElement>("button", { name: t("db.slow.grant") });
  expect(go.disabled).toBe(true);
  fireEvent.change(d.getByRole("textbox"), { target: { value: "pgsql" } });
  fireEvent.click(go);
  await waitFor(() => expect(posts).toEqual([{ url: "/api/db/pgsql/slow", body: { action: "grant", confirm: "pgsql" } }]));
  await waitFor(() => expect(jobDone).toBeTruthy());
  await act(async () => jobDone?.({ status: "ok", output: "" }));
  expect(await screen.findByText(t("db.slow.done.grant", { engine: "PostgreSQL" }))).toBeTruthy();
});

it("only MySQL says why it has no button to turn the recording off", async () => {
  show(list({ engine: "mysql", items: [query({})] }));
  expect(await screen.findByText(t("db.slow.builtin"))).toBeTruthy();
  cleanup();
  show(list({ items: [query({})], can_off: true }));
  await button("db.slow.off");
  expect(screen.queryByText(t("db.slow.builtin"))).toBeNull();
});

describe("who sees it", () => {
  const page = async (role: string) => {
    setRole(role);
    gets = { "/api/services": { services: only("mysql") }, "/api/db": { databases: { mariadb: [], mysql: ["toko"], pgsql: [] }, system: [] }, "/api/db/sizes": { sizes: {} }, "/api/db/mysql/slow": list({ engine: "mysql" }) };
    render(<Databases sub="lambat" />);
    await screen.findAllByText("toko");
    await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
    return asked.includes("/api/db/mysql/slow");
  };
  it("an admin", async () => {
    expect(await page("admin")).toBe(true);
    expect(document.getElementById("lambat")).toBeTruthy();
  });
  it.each(["viewer", "operator"])("not a %s: the server refuses it, so it is not asked", async (role) => {
    expect(await page(role)).toBe(false);
    expect(document.getElementById("lambat")).toBeNull();
  });
});
