// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let answer: () => Promise<unknown> = async () => ({ ok: true });

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    asked.push(u);
    const v = gets[u];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return answer();
  },
}));

import { ApiError } from "../../api";
import { setLang, t } from "../../i18n";
import type { ServiceInfo } from "../../data";
import { setRole } from "../../role";
import { clearSharedPolls } from "../../sharedPoll";
import Databases from "../../pages/Databases";
import { SlowQueries } from "./SlowQueries";
import type { Engine } from "./engines";
import type { SlowList } from "./slow";

const PW = "sandi-contoh-contoh";
const NAME: Record<Engine, string> = { mariadb: "MariaDB", mysql: "MySQL", pgsql: "PostgreSQL" };
const SVC: Record<Engine, string> = { mariadb: "mariadb", mysql: "mysql", pgsql: "postgresql" };
const svc = (id: string, state: ServiceInfo["state"]): ServiceInfo => ({ id, label: id, group: "Database", kind: "", version: "1", state, port: 1, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: true });
const svcs = (...on: Engine[]) => (Object.keys(SVC) as Engine[]).map((e) => svc(SVC[e], on.includes(e) ? "running" : "not_installed"));
const list = (o: Partial<SlowList>): SlowList => ({ engine: "mysql", state: "on", why: "", counts: "all", threshold: 0.5, restart: false, sites: [], can_on: false, can_off: false, can_clear: false, since: null, cut: false, more: 0, items: [], ...o });
const refused = (engine: Engine = "mysql") => list({ engine, state: "denied", why: "login" });
const show = (d: SlowList, onLogin?: () => void) => {
  gets[`/api/db/${d.engine}/slow`] = d;
  return render(<SlowQueries svcs={svcs(d.engine)} onLogin={onLogin} />);
};
const field = () => document.querySelector<HTMLInputElement>("form input");
const button = (k: string) => screen.getByRole<HTMLButtonElement>("button", { name: t(k) });
const type = async (v: string) => {
  await waitFor(() => expect(field()).toBeTruthy());
  fireEvent.change(field()!, { target: { value: v } });
};

beforeEach(() => { gets = {}; asked = []; posts = []; answer = async () => ({ ok: true }); setLang("id"); setRole("admin"); clearSharedPolls(); });
afterEach(() => { cleanup(); setRole("admin"); });

describe("a password that the server refused", () => {
  it.each(["mariadb", "mysql", "pgsql"] as Engine[])("%s: can be entered on the spot, for the account that the panel uses", async (engine) => {
    show(refused(engine));
    await type(PW);
    expect(screen.getByLabelText(t("db.login.pw", { account: engine === "pgsql" ? "dev" : "root" }))).toBe(field());
    expect([field()!.type, field()!.autocomplete, field()!.maxLength]).toEqual(["password", "off", 256]);
    expect(document.body.textContent).not.toContain("db.env");
    fireEvent.click(button("db.login.try"));
    await waitFor(() => expect(posts).toEqual([{ url: `/api/dbroot/${engine}/login`, body: { password: PW } }]));
  });

  it("only shows what is typed when asked, and sends nothing while it is empty", async () => {
    show(refused());
    await type("");
    expect(button("db.login.try").disabled).toBe(true);
    await type(PW);
    fireEvent.click(button("settings.users.show"));
    expect(field()!.type).toBe("text");
    fireEvent.click(button("settings.users.hide"));
    expect(field()!.type).toBe("password");
    expect(posts).toEqual([]);
  });

  it("accepted: the list is read again, the page hears about it, and the password is gone", async () => {
    const heard = vi.fn();
    show(refused(), heard);
    await type(PW);
    fireEvent.click(button("settings.users.show"));
    fireEvent.click(button("db.login.try"));
    expect(await screen.findByText(t("db.login.ok", { engine: "MySQL" }))).toBeTruthy();
    expect([field()!.value, field()!.type]).toEqual(["", "password"]); // the mock still says refused, so the field is there
    expect(asked.filter((u) => u === "/api/db/mysql/slow")).toHaveLength(2);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(document.body.innerHTML).not.toContain(PW);
  });

  it("the field goes away with the problem", async () => {
    show(refused());
    await type(PW);
    gets["/api/db/mysql/slow"] = list({});
    fireEvent.click(button("db.login.try"));
    expect(await screen.findByText(t("db.slow.none.t"))).toBeTruthy();
    expect(field()).toBeNull();
  });

  it.each([["id", "MySQL menolak kata sandi ini. Tidak ada yang berubah."], ["en", "MySQL refused this password. Nothing has changed."]] as const)("refused again (%s): it says so, and a typing error can be corrected", async (lang, says) => {
    setLang(lang);
    answer = async () => { throw new ApiError(422, "x", { error: "MySQL menolak kata sandi ini. Tidak ada yang berubah", code: "err.databases.password_refused", args: { engine: "MySQL" } }); };
    const heard = vi.fn();
    show(refused(), heard);
    await type(PW);
    fireEvent.click(button("db.login.try"));
    expect(await screen.findByText(says)).toBeTruthy();
    expect([field()!.value, field()!.getAttribute("aria-invalid")]).toEqual([PW, "true"]);
    expect(button("db.login.try").disabled).toBe(false);
    expect(heard).not.toHaveBeenCalled();
    expect(asked).toEqual(["/api/db/mysql/slow"]);
  });

  it("a reason of the CLI is translated", async () => {
    setLang("en");
    answer = async () => { throw new ApiError(422, "x", { error: "akun root tidak boleh masuk ke MySQL, apa pun kata sandinya: akunnya tidak ada, dikunci, atau tidak diizinkan dari Mac ini. Tidak ada yang berubah" }); };
    show(refused());
    await type(PW);
    fireEvent.click(button("db.login.try"));
    expect(await screen.findByText(/^the account root may not sign in to MySQL, whatever the password/)).toBeTruthy();
  });

  it("cannot be sent twice", async () => {
    let done: (v: unknown) => void = () => {};
    answer = () => new Promise((r) => (done = r));
    show(refused());
    await type(PW);
    fireEvent.click(button("db.login.try"));
    expect(button("db.login.trying").disabled).toBe(true);
    expect(field()!.readOnly).toBe(true);
    await act(async () => done({ ok: true }));
    expect(posts).toHaveLength(1);
  });

  it("another engine starts with an empty field", async () => {
    gets = { "/api/db/mariadb/slow": refused("mariadb"), "/api/db/mysql/slow": refused("mysql") };
    render(<SlowQueries svcs={svcs("mariadb", "mysql")} />);
    await type(PW);
    fireEvent.click(screen.getByRole("tab", { name: /MySQL/ }));
    await screen.findByText(t("db.slow.login.t", { engine: "MySQL" }));
    expect(field()!.value).toBe("");
  });
});

describe("where the field would not help, or may not be used", () => {
  it.each(["viewer", "operator"])("a %s reads what is wrong and who can solve it", async (role) => {
    setRole(role);
    show(refused());
    expect(await screen.findByText(t("db.slow.login.ro", { engine: "MySQL" }))).toBeTruthy();
    expect(field()).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("no stored password at all", async () => {
    show(list({ state: "denied", why: "none" }));
    expect(await screen.findByText(t("db.slow.nopw.t", { engine: NAME.mysql }))).toBeTruthy();
    expect(field()).toBeNull();
  });

  it.each([{ state: "denied", why: "rights" }, { state: "denied", why: "file" }, { state: "down" }, { state: "missing" }, { state: "off", can_on: true }, {}] as Partial<SlowList>[])("%o", async (o) => {
    show(list(o));
    await waitFor(() => expect(document.querySelector("[data-empty]")).toBeTruthy());
    expect(field()).toBeNull();
  });
});

it("the rest of the page reads again what the old password could not", async () => {
  gets = {
    "/api/services": { services: svcs("mysql") }, "/api/db": { databases: { mariadb: [], mysql: [], pgsql: [] }, system: [] }, "/api/db/sizes": { sizes: {} }, "/api/db/mysql/slow": refused(),
    "/api/dbcfg/mysql": { engine: "mysql", keys: [{ key: "max_connections", value: "", live: "", hint: "" }] },
  };
  render(<Databases sub="lambat" />);
  const pw = await screen.findByLabelText(t("db.login.pw", { account: "root" }));
  const own = await screen.findByLabelText("max_connections");
  fireEvent.change(own, { target: { value: "150" } });
  const before = [...asked];
  gets["/api/db"] = { databases: { mariadb: [], mysql: ["toko"], pgsql: [] }, system: [] };
  gets["/api/db/mysql/slow"] = list({});
  gets["/api/dbcfg/mysql"] = { engine: "mysql", keys: [{ key: "max_connections", value: "", live: "151", hint: "" }] };
  fireEvent.change(pw, { target: { value: PW } });
  fireEvent.click(button("db.login.try"));
  expect((await screen.findAllByText("toko")).length).toBeGreaterThan(0);
  await waitFor(() => expect(document.body.textContent).toContain("151"));
  for (const u of ["/api/db", "/api/db/sizes", "/api/dbcfg/mysql"]) expect(asked.filter((x) => x === u).length, u).toBeGreaterThan(before.filter((x) => x === u).length);
  expect(screen.getByLabelText<HTMLInputElement>("max_connections").value).toBe("150");
});
