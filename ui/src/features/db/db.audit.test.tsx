// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let posts: { url: string; body: any }[] = [];
let jobDone: ((j: { status: string; output: string }) => void) | undefined;

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return { job: 1 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _l: string, done?: typeof jobDone) => void (jobDone = done),
}));

import { setLang, t } from "../../i18n";
import { clearSharedPolls } from "../../sharedPoll";
import Databases from "../../pages/Databases";
import Deploy from "../../pages/Deploy";
import { engineOption, usableEngine } from "./engines";
import type { ServiceInfo } from "../../data";

const svc = (id: string, state: ServiceInfo["state"], port: number): ServiceInfo => ({ id, label: id, group: "Database", kind: "", version: "1", state, port, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: true });
const services = (a: ServiceInfo["state"], b: ServiceInfo["state"], c: ServiceInfo["state"]) => [svc("mariadb", a, 3306), svc("mysql", b, 3307), svc("postgresql", c, 5432)];
const dbs = (o: object) => ({ databases: { mariadb: [], mysql: [], pgsql: [], ...o }, system: ["dev"] });

beforeEach(() => {
  gets = { "/api/db/sizes": { sizes: {} } };
  posts = [];
  jobDone = undefined;
  clearSharedPolls();
  setLang("id");
});
afterEach(cleanup);

it("the Create button on the PostgreSQL card opens the form for PostgreSQL, not MariaDB", async () => {
  gets["/api/services"] = { services: services("running", "running", "running") };
  gets["/api/db"] = dbs({ mariadb: ["toko"] });
  render(<Databases />);
  const title = await screen.findByText(t("empty.db.engine", { engine: "postgresql" }));
  fireEvent.click(within(title.closest(".es") as HTMLElement).getByRole("button"));
  const dlg = await screen.findByRole("dialog");
  expect((within(dlg).getByLabelText(t("db.add.engine")) as HTMLSelectElement).value).toBe("pgsql");
  fireEvent.change(within(dlg).getByLabelText(t("db.add.name")), { target: { value: "app" } });
  await act(async () => { fireEvent.submit(dlg.querySelector("form")!); });
  expect(posts[0]).toEqual({ url: "/api/db", body: { name: "app", engine: "pgsql" } });
});

it("an engine that is stopped cannot be chosen and the reason is written; all stopped: the form says so before it is sent", async () => {
  const some = services("not_installed", "stopped", "running");
  expect(usableEngine(some)).toBe("pgsql");
  expect(usableEngine(undefined)).toBe("mariadb"); // status not read yet: no guessing
  expect(usableEngine(services("not_installed", "stopped", "not_installed"))).toBe("mysql"); // all off: the installed one only has to be started
  expect(engineOption(some, "mysql")).toBe(`mysql (port 3307) · ${t("svc.state.stopped")}`);
  gets["/api/services"] = { services: services("stopped", "stopped", "stopped") };
  gets["/api/db"] = dbs({});
  render(<Databases />);
  await waitFor(() => expect(screen.getAllByText(t("manage.db.openApps"))).toHaveLength(3));
  fireEvent.click(screen.getByRole("button", { name: t("db.create") }));
  const dlg = await screen.findByRole("dialog");
  expect(within(dlg).getByText(t("manage.db.noneUp"))).toBeTruthy();
  fireEvent.change(within(dlg).getByLabelText(t("db.add.name")), { target: { value: "app" } });
  expect((dlg.querySelector("button.btn-primary") as HTMLButtonElement).disabled).toBe(true);
});

it("a server that is not installed does not offer a password change, settings, or the Redis browser", async () => {
  gets["/api/services"] = { services: [...services("not_installed", "running", "not_installed"), svc("redis", "not_installed", 6379)] };
  gets["/api/db"] = dbs({ mysql: ["toko"] });
  gets["/api/dbcfg/mysql"] = { keys: [] };
  render(<Databases />);
  const card = (await screen.findByText(t("db.root.title"))).closest(".card") as HTMLElement;
  await waitFor(() => expect(within(card).getAllByRole("button")).toHaveLength(1));
  expect(screen.getAllByRole("tab").map((e) => e.textContent!.trim())).toEqual(["MySQL"]);
  expect(screen.queryByText(t("db.rd.title"))).toBeNull();
});

it("the deploy result is shown right below its steps, before the webhook settings", async () => {
  gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", steps: [{ id: "git_pull", label: "git pull", on: true }], git: null };
  gets["/api/sites/toko/hook"] = { configured: false };
  render(<Deploy name="toko" />);
  const go = await screen.findByRole("button", { name: t("ops.dp.run", { n: 1 }) });
  await act(async () => { fireEvent.click(go); });
  await act(async () => { jobDone?.({ status: "gagal", output: "BARIS-GALAT" }); });
  const titles = [...document.querySelectorAll("h2.card-title")].map((e) => e.textContent?.trim());
  expect(titles).toEqual([t("ops.dp.project"), t("ops.dp.steps"), t("ops.dp.resultBad"), t("ops.dph.title"), t("ops.wh.title")]);
});
