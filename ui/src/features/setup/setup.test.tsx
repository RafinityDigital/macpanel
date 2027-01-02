// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let role = "admin";
let gets: Record<string, unknown> = {};
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let refuse = "";

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  getRole: () => role,
  get: async (u: string) => {
    asked.push(u);
    const v = gets[u] ?? gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    if (v instanceof Error) throw v;
    return structuredClone(v);
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    if (refuse) throw new Error(refuse);
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import { setLang, t } from "../../i18n";
import { snapshotJobs } from "../../jobs";
import { clearSharedPolls } from "../../sharedPoll";
import Apps from "../../pages/Apps";
import Databases from "../../pages/Databases";
import Runtimes from "../../pages/Runtimes";
import type { ServiceInfo } from "../../data";
import InstallDialog, { type Plan } from "./InstallDialog";
import SetupHealth from "./SetupHealth";
import StartCard from "./StartCard";
import type { Check } from "./model";
import { AsViewer } from "../../readonly.testkit";

const CHECK = "/api/setup/check";
const row = (id: string, level: Check["level"], ok: boolean, next = "", why = "sebabnya"): Check => ({ id, level, ok, what: `${id} butir`, next, why: ok ? "" : why });
const setup = (checks: Check[], more: object = {}) => ({ checks, checked: 100, now: 112, hidden: false, ...more });
const plan = (o: Partial<Plan> = {}): Plan => ({ label: "MariaDB 11.8", ready: false, installed: false, download: 53_400_000, packages: 4, disk: 406_900_000, free: 77_700_000_000, port: 3306, data: "new", online: true, blocks: [], ...o });
const svc = (id: string, state: ServiceInfo["state"], port = 0): ServiceInfo => ({ id, label: id, group: "Database", kind: "", version: "1", state, port, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: false });
const services = (up: string[]) => ({ services: ["mariadb", "mysql", "postgresql", "redis"].map((id, i) => svc(id, up.includes(id) ? "running" : "not_installed", 3306 + i)) });
const job = (status: string, output = "") => ({ id: 7, at: 1, started: 1, ended: 0, action: "db_install MariaDB", status, user: "admin", code: 0, size: 1, output });

/** Let the job tracker poll: it asks after 0.6 s, then every 1.5 s. */
const tick = (ms = 1600) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  role = "admin";
  refuse = "";
  asked = [];
  posts = [];
  gets = { "/api/jobs/active": { jobs: [], now: 1 }, "/api/db/sizes": { sizes: {} }, "/api/db": { databases: { mariadb: [], mysql: [], pgsql: [] }, system: ["dev"] } };
  clearSharedPolls();
  setLang("id");
});
afterEach(async () => {
  gets["/api/jobs/7"] = job("ok"); // let a job left running by the test end, so the next test starts clean
  await tick(12_000);
  cleanup();
  vi.useRealTimers();
});

describe("Start here card", () => {
  it("lists the open steps in the order lab gives, each with the place to do it", async () => {
    gets[CHECK] = setup([row("answers", "must", true), row("php", "todo", false), row("composer", "todo", false), row("database", "todo", false), row("mysql", "opt", false), row("ca", "todo", false, "mkcert -install"), row("site", "todo", false), row("mise", "todo", false)]);
    render(<StartCard />);
    const items = await screen.findAllByRole("listitem");
    expect(items.map((li) => li.querySelector("strong")!.textContent)).toEqual(["Php butir", "Composer butir", "Database butir", "Ca butir"]);
    expect(items.map((li) => within(li).getByRole("link").getAttribute("href"))).toEqual(["#/runtime", "#/runtime/composer", "#/database", "#/pengaturan/pemasangan"]);
    expect(items[0].textContent).toContain("Sebabnya.");
    expect(screen.getByRole("link", { name: t("setup.card.more", { n: 2 }) }).getAttribute("href")).toBe("#/pengaturan/pemasangan");
    expect(asked[0]).toBe(`${CHECK}?lang=id&card=1`);
  });

  it("leaves out engines that are down, because the headline below already names them", async () => {
    gets[CHECK] = setup([row("redis", "todo", false, "macpanel service start redis"), row("site", "todo", false)]);
    render(<StartCard />);
    expect(await screen.findAllByRole("listitem")).toHaveLength(1);
    expect(document.body.textContent).toContain(t("setup.card.desc", { n: 1 }));
  });

  it.each([
    ["everything is done", setup([row("answers", "must", true), row("mysql", "opt", false)]), "admin"],
    ["only an engine is down", setup([row("mysql", "todo", false)]), "admin"],
    ["it was closed on another device", setup([row("php", "todo", false)], { hidden: true }), "admin"],
    ["the account is read-only", setup([row("php", "todo", false)]), "viewer"],
    ["the checks cannot be read", new Error("offline"), "admin"],
  ])("does not show when %s", async (_why, answer, as) => {
    gets[CHECK] = answer;
    role = as;
    const { container } = render(<StartCard />);
    await tick(50);
    expect(asked).toHaveLength(as === "viewer" ? 0 : 1); // a check runs lab on the Mac: not for a card that never shows
    expect(container.innerHTML).toBe("");
  });

  it("is closed on the server, and the focus does not get lost", async () => {
    gets[CHECK] = setup([row("php", "todo", false)]);
    render(<main id="main" tabIndex={-1}><StartCard /></main>);
    const close = await screen.findByRole("button", { name: t("setup.card.close") });
    gets[CHECK] = setup([], { hidden: true });
    fireEvent.click(close);
    await waitFor(() => expect(screen.queryByText(t("setup.card.title"))).toBeNull());
    expect(posts).toEqual([{ url: "/api/setup/card", body: { hidden: true } }]);
    expect(document.activeElement?.id).toBe("main");
  });

  it("stays and says why when closing fails", async () => {
    gets[CHECK] = setup([row("php", "todo", false)]);
    refuse = "gagal menyimpan pengaturan";
    render(<StartCard />);
    fireEvent.click(await screen.findByRole("button", { name: t("setup.card.close") }));
    expect(await screen.findByText(refuse)).toBeTruthy();
    expect(screen.getByText(t("setup.card.title"))).toBeTruthy();
  });
});

describe("Installation health", () => {
  const item = (name: string) => screen.getByText(name).closest("li") as HTMLElement;

  it("says done, up to you, or failed, with the reason and the next step", async () => {
    gets[CHECK] = setup([
      row("nginx_conf", "must", false, "nginx -t", "[emerg] baris 3"),
      row("ca", "todo", false, "mkcert -install"),
      row("dns", "todo", false, "sudo mkdir -p /etc/resolver"),
      row("mise", "todo", false, "macpanel setup mise"),
      row("redis", "opt", false, "macpanel setup redis", "opsional"),
      row("php", "todo", true),
    ]);
    render(<SetupHealth />);
    expect((await screen.findByText(new RegExp(t("setup.sum.bad")))).textContent).toContain("12");
    expect(item("Nginx_conf butir").textContent).toMatch(new RegExp(`${t("setup.st.bad")}.*\\[emerg\\] baris 3`));
    expect(item("Php butir").textContent).toContain(t("setup.st.ok"));
    expect(within(item("Php butir")).queryByRole("link")).toBeNull();
    expect(within(item("mise butir")).getByRole("link").getAttribute("href")).toBe("#/runtime/mise"); // the program name stays in lower case
    expect(within(item("Redis butir")).getByRole("link", { name: /Pasang Redis/ }).getAttribute("href")).toBe("#/database/redis");
    expect(item("Redis butir").textContent).toContain(t("setup.st.opt"));
    // mkcert asks for the Mac password without the word sudo in the command
    for (const [name, label] of [["Nginx_conf butir", "setup.cmd"], ["Ca butir", "setup.cmd.sudo"], ["Dns butir", "setup.cmd.sudo"]]) expect(within(item(name)).getByText(t(label as "setup.cmd"))).toBeTruthy();
    expect(within(item("Dns butir")).getByRole("button", { name: /Salin/ })).toBeTruthy();
  });

  it("does not repeat the engines as optional while there is no database at all", async () => {
    gets[CHECK] = setup([row("database", "todo", false), row("mariadb", "opt", false), row("mysql", "opt", false), row("redis", "opt", false)]);
    render(<SetupHealth />);
    expect(await screen.findByText("Redis butir")).toBeTruthy();
    expect(screen.queryByText("Mysql butir")).toBeNull();
    expect(screen.getByText(t("setup.sum.left", { n: 1 }), { exact: false })).toBeTruthy();
  });

  it("really checks again, and shows the closed card again on request", async () => {
    gets[CHECK] = setup([row("site", "todo", false)], { hidden: true });
    render(<SetupHealth />);
    fireEvent.click(await screen.findByRole("button", { name: t("setup.again") }));
    await waitFor(() => expect(asked).toContain(`${CHECK}?fresh=1&lang=id`));
    await waitFor(() => expect((screen.getByRole("button", { name: t("setup.card.show") }) as HTMLButtonElement).disabled).toBe(false));
    gets[CHECK] = setup([row("site", "todo", false)]);
    fireEvent.click(screen.getByRole("button", { name: t("setup.card.show") }));
    await waitFor(() => expect(screen.queryByRole("button", { name: t("setup.card.show") })).toBeNull());
    expect(posts).toEqual([{ url: "/api/setup/card", body: { hidden: false } }]);
  });

  it.each(["sudo mkdir -p /etc/resolver", "mkcert -install", "macpanel dns lock"])("warns that the Mac password will be asked for: %s", async (cmd) => {
    gets[CHECK] = setup([row("dns", "todo", false, cmd)]);
    render(<SetupHealth />);
    expect(await screen.findByText(t("setup.cmd.sudo"))).toBeTruthy();
    expect(screen.queryByText(t("setup.cmd"))).toBeNull();
  });

  it("does not offer to show the card again when it would be empty", async () => {
    gets[CHECK] = setup([row("mysql", "todo", false, "macpanel service start mysql")], { hidden: true });
    render(<SetupHealth />);
    expect(await screen.findByText("Mysql butir")).toBeTruthy();
    expect(screen.queryByRole("button", { name: t("setup.card.show") })).toBeNull();
  });

  it("shows a read-only account the state without commands; the button that changes something is locked", async () => {
    role = "viewer";
    gets[CHECK] = setup([row("php", "todo", false), row("dns", "todo", false, "sudo true")], { hidden: true });
    render(<AsViewer><SetupHealth /></AsViewer>);
    expect(await screen.findByText("Dns butir")).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
    await waitFor(() => expect(screen.getAllByRole<HTMLButtonElement>("button").map((b) => [b.textContent, b.disabled])).toEqual([[t("setup.again"), false], [t("setup.card.show"), true]]));
  });

  it("a check that fails is an error, not an empty list", async () => {
    gets[CHECK] = new Error("gagal memeriksa pemasangan");
    render(<SetupHealth />);
    expect(await screen.findByText(/gagal memeriksa pemasangan/i)).toBeTruthy();
    expect(screen.queryByText(t("setup.sum.ok"), { exact: false })).toBeNull();
  });
});

describe("install dialog", () => {
  const go = () => screen.getByRole("button", { name: /^Pasang / }) as HTMLButtonElement;
  const facts = () => [...document.querySelectorAll("dd")].map((d) => d.textContent);
  const reason = () => document.getElementById(go().getAttribute("aria-describedby")!)!.textContent;

  it("shows size, disk space, port and data before anything happens", async () => {
    gets["/api/setup/plan/mariadb"] = plan();
    render(<InstallDialog part="mariadb" onClose={() => {}} />);
    await screen.findByText(t("setup.in.download"));
    expect(facts()).toEqual(["53,4 MB (4 paket)", "407 MB, sisa 77,7 GB", "3306, hanya bisa dibuka dari Mac ini", t("setup.in.data.new")]);
    expect(go().disabled).toBe(false);
    expect(posts).toEqual([]);
  });

  it("an unreadable size is unknown, never zero, and an offline download server is named", async () => {
    gets["/api/setup/plan/redis"] = plan({ label: "Redis", download: null, disk: null, packages: 1, data: null, online: false });
    render(<InstallDialog part="redis" onClose={() => {}} />);
    expect(await screen.findByText(t("setup.in.offline"))).toBeTruthy();
    expect(facts().slice(0, 2)).toEqual([t("setup.in.unknown"), t("setup.in.space", { need: t("setup.in.unknown"), free: "77,7 GB" })]);
    expect(reason()).toBe(t("setup.in.try"));
  });

  it("does not call an installation ready when nothing could be checked, but lets it be tried", async () => {
    gets["/api/setup/plan/redis"] = new Error("gagal membaca rencana pemasangan");
    render(<InstallDialog part="redis" onClose={() => {}} />);
    expect(await screen.findByText(/gagal membaca rencana pemasangan/i)).toBeTruthy();
    expect(reason()).toBe(t("setup.in.try"));
    expect(go().disabled).toBe(false);
  });

  it("what is in the way blocks the button until a new check says it is gone", async () => {
    gets["/api/setup/plan/mysql"] = plan({ label: "MySQL 8.4", blocks: [{ code: "port", text: "port 3307 sedang dipakai DBngin (mysqld, PID 412). Tutup program itu, lalu coba lagi" }] });
    render(<InstallDialog part="mysql" onClose={() => {}} />);
    expect(await screen.findByText("Port 3307 sedang dipakai DBngin (mysqld, PID 412). Tutup program itu, lalu coba lagi.")).toBeTruthy();
    expect(go().disabled).toBe(true);
    gets["/api/setup/plan/mysql"] = plan({ label: "MySQL 8.4" });
    fireEvent.click(screen.getByRole("button", { name: t("setup.again") }));
    await waitFor(() => expect(go().disabled).toBe(false));
  });

  it("an installed part offers nothing to install", async () => {
    gets["/api/setup/plan/mise"] = plan({ label: "mise", ready: true, port: null, data: null });
    render(<InstallDialog part="mise" onClose={() => {}} />);
    expect(await screen.findByText(t("setup.in.ready", { name: "mise" }))).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Pasang / })).toBeNull();
  });

  it("a refusal stays in the open dialog", async () => {
    gets["/api/setup/plan/redis"] = plan({ label: "Redis" });
    refuse = "akun ini hanya bisa melihat";
    const onClose = vi.fn();
    render(<InstallDialog part="redis" onClose={onClose} />);
    await screen.findByText(t("setup.in.download"));
    fireEvent.click(go());
    expect(await screen.findByText(refuse)).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    expect(go().disabled).toBe(false);
  });

  it.each([
    ["ok", "OK: selesai", { tone: "ok", text: "MariaDB 11.8 terpasang dan berjalan." }],
    ["gagal", "x\nlab: berhenti di langkah 1 dari 3 (mengunduh): gagal", { tone: "bad", text: expect.stringContaining("Berhenti di langkah 1 dari 3 (mengunduh): gagal.") }],
  ])("reports how the job ended: %s", async (status, output, note) => {
    gets["/api/setup/plan/mariadb"] = plan();
    gets["/api/jobs/7"] = job(status, output);
    const onEnd = vi.fn();
    const onClose = vi.fn();
    render(<InstallDialog part="mariadb" onClose={onClose} onEnd={onEnd} />);
    await screen.findByText(t("setup.in.download"));
    fireEvent.click(go());
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(posts).toEqual([{ url: "/api/db/mariadb/install", body: { lang: "id" } }]);
    await tick();
    expect(onEnd).toHaveBeenCalledWith(note);
  });
});

describe("pages", () => {
  it("Databases without any engine offers one to choose, and shows it as soon as its job ends", async () => {
    gets["/api/services"] = services([]);
    gets["/api/setup/plan/mariadb"] = plan();
    gets["/api/jobs/7"] = job("berjalan");
    gets["/api/dbcfg/mariadb"] = { keys: [] };
    render(<Databases />);
    await screen.findByText(t("setup.pick.title"));
    expect(screen.queryByText(t("db.ver.cardTitle"))).toBeNull();
    expect(screen.queryByRole("button", { name: t("db.create") })).toBeNull(); // nothing to create a database in yet
    fireEvent.click(screen.getAllByRole("button", { name: /^Pasang/ })[0]);
    fireEvent.click(await screen.findByRole("button", { name: "Pasang MariaDB" }));
    await waitFor(() => expect((screen.getByRole("button", { name: /Sedang dipasang/ }) as HTMLButtonElement).disabled).toBe(true));
    setLang("en"); // the title of a running job stays in the old language; the button must not come back to life
    await tick();
    expect((screen.getByRole("button", { name: /Installing/ }) as HTMLButtonElement).disabled).toBe(true);
    setLang("id");
    gets["/api/services"] = services(["mariadb"]);
    gets["/api/jobs/7"] = job("ok");
    await tick();
    await waitFor(() => expect(screen.queryByText(t("setup.pick.title"))).toBeNull());
    expect(screen.getByText(t("empty.db.engine", { engine: "mariadb" }))).toBeTruthy();
    expect(screen.getAllByRole("button", { name: t("db.create") }).length).toBeGreaterThan(0);
    expect(snapshotJobs()[0].status).toBe("ok");
  });

  it("Databases offers a missing engine and Redis where they would be, not a trip to another page", async () => {
    gets["/api/services"] = services(["mariadb"]);
    gets["/api/dbcfg/mariadb"] = { keys: [] };
    render(<Databases />);
    await screen.findByText(t("setup.pick.mysql"));
    expect(screen.getAllByRole("button", { name: /^Pasang (mysql|postgresql|Redis)$/ })).toHaveLength(3);
    expect(screen.queryByText(t("manage.db.openApps"))).toBeNull();
  });

  it("Apps has an install button for an engine, without saying that it cannot be installed", async () => {
    gets["/api/services"] = services(["mariadb"]);
    gets["/api/setup/plan/mysql"] = plan({ label: "MySQL 8.4" });
    render(<Apps sub="" />);
    await waitFor(() => expect(document.getElementById("app-mysql")).toBeTruthy());
    const line = document.getElementById("app-mysql")!;
    expect(line.textContent).not.toContain(t("apps.noInstall"));
    fireEvent.click(within(line).getByRole("button", { name: /^Pasang/ }));
    expect(await screen.findByRole("dialog", { name: "Pasang MySQL 8.4" })).toBeTruthy();
  });

  it("Runtimes without mise offers to install it instead of four empty cards", async () => {
    Object.assign(gets, { "/api/php": { php: [] }, "/api/php/default": { default: "", installed: [], sites: [] }, "/api/composer": { installed: true, version: "2", php: "", outdated: false, latest: "" } });
    gets["/api/runtime"] = { runtimes: [], missing: true };
    render(<Runtimes />);
    expect(await screen.findByText(t("setup.mise.t"))).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Node.js" })).toBeNull();
    expect(screen.getByRole("button", { name: "Pasang mise" })).toBeTruthy();
  });
});
