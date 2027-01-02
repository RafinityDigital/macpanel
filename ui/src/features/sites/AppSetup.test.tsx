// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let asked: string[] = [];
let posts: { url: string; body: any }[] = [];
let jobs: { id: number; label: string; done: (j: { status: string; output: string }) => void }[] = [];

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    asked.push(u);
    const v = gets[u] ?? gets[u.split("?")[0]];
    if (v instanceof Error) throw v;
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return { job: posts.length };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (id: number, label: string, done: (j: any) => void) => void jobs.push({ id, label, done }),
}));

import { setLang, t } from "../../i18n";
import { AddSite } from "./AddSite";
import { appName, hasShellSigns, nextFolder, pickRuntime, randomSecret, type AppCheck, type EnvKey } from "./appCheck";

const type = (el: Element, value: string) => fireEvent.change(el, { target: { value } });
const label = (text: string) => screen.getByLabelText(text) as HTMLInputElement;
const field = (key: string, args?: Record<string, string>) => label(t(key, args));
const button = (key: string) => screen.getByRole("button", { name: t(key) }) as HTMLButtonElement;
const click = (key: string) => act(async () => void fireEvent.click(button(key)));
const submit = () => act(async () => void fireEvent.submit(document.querySelector("[role=dialog] form")!));
const settle = (i: number, status: string, output: string) => act(async () => jobs[i].done({ status, output }));
const text = () => screen.getByRole("dialog").textContent ?? "";
const key = (k: string, o: Partial<EnvKey> = {}): EnvKey => ({ key: k, value: "", secret: false, make: false, ...o });
const row = (o: object = {}) => ({ path: "toko", dir: "/srv/www/toko", name: "toko", kind: "app", mode: "", root: "", roots: ["."], need: "", php: "", usable: true, ...o });
// The example in the contract between the panel and `macpanel site app-check`.
const CHECK: AppCheck = {
  ok: true, why: "", text: "", kind: "node", framework: "express", runtime: "24", versions: ["22.23.5", "24.22.3"], build: "npm run build", run: "npm start", targets: [], lock: "npm",
  env: { exists: false, example: ".env.example", keys: [key("SESSION_SECRET", { secret: true, make: true })], missing: [] }, db: { suggest: "", keys: [] }, warn: [],
};
let done: unknown[][] = [];
const check = (o: Partial<AppCheck> = {}) => void (gets["/api/sites/app"] = { ...CHECK, ...o });

beforeEach(() => {
  gets = {
    "/api/php": { php: [{ version: "8.4", installed: true }] },
    "/api/php/default": { default: "8.4", installed: ["8.4"] },
    "/api/services": { services: [{ id: "mariadb", label: "MariaDB", state: "running", port: 3306, installed: true }, { id: "postgresql", label: "PostgreSQL", state: "stopped", port: 5432, installed: true }] },
    "/api/runtime": { runtimes: [{ tool: "python", version: "3.13.2", pruned: false }, { tool: "python", version: "3.12.9", pruned: true }, { tool: "node", version: "24.22.3", pruned: false }] },
    "/api/sites/folders": { folders: [row()], more: 0, replaced: [] },
  };
  check();
  asked = [];
  posts = [];
  jobs = [];
  done = [];
  setLang("id");
});
afterEach(cleanup);

/** Add site > Existing folder > the folder > Continue. */
const open = async (folder = "toko") => {
  const view = render(<AddSite onClose={() => done.push(["closed"])} onDone={(...a) => done.push(a)} />);
  await click("src.folder");
  await act(async () => type(field("src.f.pick"), folder));
  await submit();
  return view;
};

describe("the way to the second step", () => {
  it("a folder with an app asks for nothing but Continue, and creates nothing yet", async () => {
    await open();
    expect(screen.getByRole("dialog", { name: t("src.app.title") })).toBeTruthy();
    expect(asked).toContain("/api/sites/app?folder=toko");
    expect(text()).toContain("~/MacPanel/wwwroot/toko");
    expect(posts).toEqual([]);
    await click("src.app.back");
    expect(field("src.f.pick").value).toBe("toko");
  });

  it("a cloned app goes straight to it, with the name that was chosen for the site", async () => {
    render(<AddSite onClose={() => {}} onDone={(...a) => done.push(a)} />);
    await click("src.git");
    type(field("src.g.url"), "https://github.com/org/Toko.git");
    await submit();
    await settle(0, "sebagian", "== klon repositori ==\nSEBAGIAN BERHASIL. Kodenya ada di ~/MacPanel/wwwroot/toko\nLANJUT: toko\n");
    expect(screen.getByRole("dialog", { name: t("src.app.title") })).toBeTruthy();
    expect(asked).toContain("/api/sites/app?folder=toko");
    expect(field("dev.col.name").value).toBe("toko");
  });

  it("code that was not recognised as an app can be opened as one, and so can a typed path", async () => {
    gets["/api/sites/folders"] = { folders: [row({ path: "org/api", name: "api", kind: "unknown" }), row({ path: "blog", kind: "wordpress", mode: "php", root: "." })], more: 0, replaced: [] };
    render(<AddSite onClose={() => {}} onDone={() => {}} />);
    await click("src.folder");
    await act(async () => type(field("src.f.pick"), "blog"));
    expect(screen.queryByRole("option", { name: t("src.f.modeApp") })).toBeNull();
    await act(async () => type(field("src.f.pick"), "org/api"));
    type(field("dev.site.kind"), "app");
    await submit();
    expect(asked).toContain("/api/sites/app?folder=org%2Fapi");
    await click("src.app.back");
    await act(async () => type(field("src.f.pick"), "?"));
    type(field("dev.site.kind"), "app");
    type(field("dev.site.folder"), "~/MacPanel/wwwroot/a/b/Kasir Baru");
    await submit();
    expect(asked).toContain(`/api/sites/app?folder=${encodeURIComponent("~/MacPanel/wwwroot/a/b/Kasir Baru")}`);
    await click("src.app.back");
    expect(field("dev.site.folder").value).toBe("~/MacPanel/wwwroot/a/b/Kasir Baru");
  });
});

describe("what the form sends", () => {
  it("what was recognised, as it is", async () => {
    await open();
    expect(text()).toContain(t("src.app.found", { what: "Express (Node)" }));
    await submit();
    expect(posts).toEqual([{ url: "/api/sites/app", body: { name: "toko", folder: "toko", kind: "node", runtime: "24.22.3", build: "npm run build", run: "npm start", target: "", port: 0, db: "", env: { SESSION_SECRET: "" } } }]);
    expect(jobs[0].label).toBe(t("src.app.job", { name: "toko" }));
    expect(field("src.app.run").disabled).toBe(true);
    expect(text()).toContain(t("src.app.bg"));
    await settle(0, "ok", "OK: toko berjalan. Buka https://toko.lab");
    expect(done).toEqual([["toko", "", "app"]]);
  });

  it("every guess can be changed; a guess about one kind is not used for another", async () => {
    await open();
    type(field("dev.col.name"), "kasir");
    type(field("src.app.run"), "node server.js");
    await act(async () => type(field("src.app.kind"), "python"));
    expect(field("src.app.run").value).toBe("");
    expect(field("src.app.build").value).toBe("");
    expect([...(field("ops.in.version", { tool: "Python" }) as unknown as HTMLSelectElement).options].map((o) => o.value)).toEqual(["3.13.2"]);
    type(field("src.app.run"), "uvicorn main:app");
    type(field("ops.in.port"), "8000");
    await submit();
    expect(posts[0].body).toMatchObject({ name: "kasir", kind: "python", runtime: "3.13.2", build: "", run: "uvicorn main:app", port: 8000 });
  });

  it("a Go project with several programs: the chosen one is also the one that is built", async () => {
    check({ kind: "go", framework: "gin", runtime: "1.27", versions: ["1.27.4"], build: "go build -o bin/app ./cmd/api", run: "bin/app", targets: ["./cmd/api", "./cmd/worker"], env: { ...CHECK.env, keys: [] } });
    await open();
    type(field("src.app.target"), "./cmd/worker");
    await submit();
    expect(posts[0].body).toMatchObject({ kind: "go", target: "./cmd/worker", build: "go build -o bin/app ./cmd/worker" });
  });

  it("a command that needs a shell is stopped before it is sent, with the way to do it", async () => {
    await open();
    type(field("src.app.build"), "npm run a && npm run b");
    expect(text()).toContain(t("src.app.shell"));
    expect(button("apps.install").disabled).toBe(true);
    type(field("src.app.build"), "");
    expect(button("apps.install").disabled).toBe(false);
  });
});

describe(".env", () => {
  it("a secret is hidden, can be shown, and is made at random only where the panel may do that", async () => {
    check({ env: { ...CHECK.env, keys: [key("SESSION_SECRET", { secret: true, make: true }), key("STRIPE_KEY", { secret: true }), key("NODE_ENV", { value: "production" })] } });
    await open();
    expect([label("SESSION_SECRET").type, label("STRIPE_KEY").type, label("NODE_ENV").type]).toEqual(["password", "password", "text"]);
    const random = screen.getAllByRole("button", { name: new RegExp(`^${t("settings.users.random")}`) });
    expect(random).toHaveLength(1);
    fireEvent.click(random[0]);
    expect(label("SESSION_SECRET").type).toBe("text");
    const made = label("SESSION_SECRET").value;
    expect(made).toMatch(/^[0-9a-f]{64}$/);
    type(label("STRIPE_KEY"), "isi sendiri");
    await submit();
    expect(posts[0].body.env).toEqual({ SESSION_SECRET: made, STRIPE_KEY: "isi sendiri", NODE_ENV: "production" });
  });

  it("a long list is folded with the empty ones first, and they stay where they are while typing", async () => {
    const names = ["A1", "B2", "C3", "D4", "E5", "F6", "G7"];
    check({ env: { ...CHECK.env, keys: names.map((k) => key(k, { value: "BG".includes(k[0]) ? "" : "x" })) } });
    await open();
    const fold = screen.getByText(t("src.app.env")).closest("details")!;
    expect(fold.open).toBe(false);
    expect(fold.textContent).toContain(t("src.app.envMeta", { n: 7, empty: 2 }));
    const order = () => [...fold.querySelectorAll("label")].map((l) => l.textContent);
    expect(order()).toEqual(["B2", "G7", "A1", "C3", "D4", "E5", "F6"]);
    type(fold.querySelector("input")!, "terisi");
    expect(order()[0]).toBe("B2");
    expect(fold.textContent).toContain(t("src.app.envMeta", { n: 7, empty: 1 }));
  });

  it("a .env that is there already is left alone: only the names it lacks are shown", async () => {
    check({ env: { exists: true, example: ".env.example", keys: [key("MAIL_FROM")], missing: ["MAIL_FROM"] }, db: { suggest: "mariadb", keys: ["DB_HOST"] } });
    await open();
    expect(text()).toContain(t("src.app.envHas"));
    expect(text()).toContain("MAIL_FROM");
    expect(screen.queryByLabelText("MAIL_FROM")).toBeNull();
    expect(field("dev.site.dbOpt").value).toBe("");
    await submit();
    expect(posts[0].body).toMatchObject({ env: {}, db: "" });
  });
});

describe("a new database", () => {
  const db = { suggest: "mariadb", keys: ["DB_HOST", "DB_PASSWORD"] };
  const env = { ...CHECK.env, keys: [key("DB_HOST", { value: "localhost" }), key("DB_PASSWORD", { secret: true }), key("PORT_LAIN")] };

  it("what the project asks for is chosen, and its settings are not asked", async () => {
    check({ db, env });
    await open();
    expect(field("dev.site.dbOpt").value).toBe("mariadb");
    expect(text()).toContain(t("src.app.dbKeys", { name: "toko" }));
    expect(screen.queryByLabelText("DB_PASSWORD")).toBeNull();
    await submit();
    expect(posts[0].body).toMatchObject({ db: "mariadb", env: { PORT_LAIN: "" } });
    expect(posts[0].body.env).not.toHaveProperty("DB_HOST");
    await settle(0, "ok", "OK: toko berjalan. Buka https://toko.lab");
    expect(done).toEqual([["toko", "toko", "app"]]);
  });

  it("without one, its settings are fields like the others", async () => {
    check({ db, env });
    await open();
    type(field("dev.site.dbOpt"), "");
    expect(label("DB_HOST").value).toBe("localhost");
    await submit();
    expect(posts[0].body).toMatchObject({ db: "", env: { DB_HOST: "localhost", DB_PASSWORD: "", PORT_LAIN: "" } });
  });

  it("an engine that is not running is not chosen by itself; settings that are not recognised are mentioned", async () => {
    check({ db: { suggest: "pgsql", keys: [] } });
    await open();
    expect(field("dev.site.dbOpt").value).toBe("");
    type(field("dev.site.dbOpt"), "mariadb");
    expect(text()).toContain(t("src.app.dbNoKeys", { name: "toko" }));
  });
});

describe("what goes wrong", () => {
  it.each(["not_app", "unsupported", "pm", "outside", "taken", "hal-baru"])("%s: the reason and the way out instead of a form", async (why) => {
    check({ ok: false, why });
    await open();
    expect(text()).toContain(t(why === "hal-baru" ? "src.app.why.unknown" : `src.app.why.${why}`));
    if (["not_app", "unsupported", "outside", "taken"].includes(why)) expect(text()).toContain(t(`src.app.way.${why}`));
    expect(screen.queryByRole("button", { name: t("apps.install") })).toBeNull();
    check();
    await click("src.app.again");
    expect(button("apps.install")).toBeTruthy();
  });

  it("the reason of `macpanel` names what it is about, so it goes before the general one", async () => {
    check({ ok: false, why: "taken", text: "folder itu sudah dipakai situs kasir" });
    await open();
    expect(text()).toContain(`Folder itu sudah dipakai situs kasir. ${t("src.app.way.taken")}`);
    expect(text()).not.toContain(t("src.app.why.taken"));
  });

  it("a runtime that is missing leads to its page, also when it is pnpm and Node itself is there", async () => {
    check({ ok: false, why: "no_runtime", text: "pnpm belum terpasang; pasang di halaman Runtime" });
    await open();
    expect(text()).toContain("Pnpm belum terpasang; pasang di halaman Runtime.");
    expect(screen.getByRole("link", { name: t("ops.in.goRt") }).getAttribute("href")).toBe("#/runtime");
    expect(screen.queryByRole("button", { name: t("apps.install") })).toBeNull();
  });

  it("a warning about the command goes away with that command", async () => {
    check({ warn: ["dev_server", "binds_all", "hal-baru"] });
    await open();
    expect([...document.querySelectorAll(".alert")].map((x) => x.textContent)).toEqual([t("src.app.w.binds_all"), t("src.app.w.dev_server")]);
    type(field("src.app.run"), "node server.js");
    expect(text()).not.toContain(t("src.app.w.dev_server"));
    expect(text()).toContain(t("src.app.w.binds_all"));
  });

  it("warnings come after the last field, so that none of them moves when one goes away", async () => {
    check({ warn: ["dev_server", "no_lock"], db: { suggest: "mariadb", keys: [] } });
    await open();
    const last = label("SESSION_SECRET");
    for (const a of document.querySelectorAll(".alert")) expect(last.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(document.querySelectorAll(".alert")).toHaveLength(2);
  });

  it("the line below the build command keeps room for what can be wrong with it", async () => {
    await open();
    expect(document.getElementById(field("src.app.build").getAttribute("aria-describedby")!)!.dataset.more).toBe(t("src.app.shell"));
  });

  it("the line below a chosen database keeps room for a name that does not fit it, so that the fields of .env stay", async () => {
    await open();
    const more = () => document.getElementById(field("dev.site.dbOpt").getAttribute("aria-describedby")!)!.dataset.more;
    type(field("dev.site.dbOpt"), "mariadb");
    expect(more()).toBe(t("manage.site.dbName"));
    type(field("dev.site.dbOpt"), "");
    expect(more()).toBeUndefined(); // without a database the name cannot be wrong for it: no empty line
  });

  it("no start command: the form is there and asks for it", async () => {
    check({ why: "no_start", run: "" });
    await open();
    expect(text()).toContain(t("src.app.why.no_start"));
    expect(field("src.app.run").required).toBe(true);
  });

  it("a folder that cannot be read says why and leaves the way back", async () => {
    gets["/api/sites/app"] = new Error("gagal memeriksa isi folder ini");
    await open();
    expect(text().toLowerCase()).toContain("gagal memeriksa isi folder ini");
    await click("src.app.back");
    expect(field("src.f.pick").value).toBe("toko");
  });

  it("a failed installation keeps what was filled in, says which step failed, and can run again", async () => {
    check({ db: { suggest: "mariadb", keys: ["DB_HOST"] } });
    await open();
    type(label("SESSION_SECRET"), "rahasia-saya");
    await submit();
    await settle(0, "gagal", "== paket ==\n== build ==\nmacpanel: build gagal: tsc berhenti dengan galat");
    expect(text()).toContain("tsc berhenti dengan galat");
    expect(text()).toContain(t("src.app.kept"));
    expect(label("SESSION_SECRET").value).toBe("rahasia-saya");
    expect(field("dev.site.dbOpt").value).toBe("mariadb");
    await submit();
    expect(posts).toHaveLength(2);
    expect(posts[1]).toEqual(posts[0]);
    expect(done).toEqual([]);
  });

  it("what the installation warns about stays open until it is read", async () => {
    await open();
    await submit();
    await settle(0, "ok", "PERINGATAN: aplikasinya mendengar di semua alamat\nOK: toko berjalan. Buka https://toko.lab");
    expect(text()).toContain("mendengar di semua alamat");
    expect(done).toEqual([]);
    await click("src.app.open");
    expect(done).toEqual([["toko", "", "app"]]);
  });

  it("closing the dialog while it installs does not move the page when it ends", async () => {
    const view = await open();
    await submit();
    view.unmount();
    await settle(0, "ok", "OK: toko berjalan. Buka https://toko.lab");
    expect(done).toEqual([]);
  });
});

describe("small parts", () => {
  it("the version: the exact one, the newest of the series, or the newest there is", () => {
    const have = ["24.9.0", "22.23.5", "24.22.3"];
    expect(["22.23.5", "24", "24.9", "20", ""].map((w) => pickRuntime(w, have))).toEqual(["22.23.5", "24.22.3", "24.9.0", "24.22.3", "24.22.3"]);
    expect(pickRuntime("24", [])).toBe("");
  });

  it("names, shell signs, the next folder and a random value", () => {
    expect([appName({ kind: "nextjs", framework: "next" }), appName({ kind: "python", framework: "fastapi" }), appName({ kind: "go", framework: "" })]).toEqual(["Next.js", "FastAPI (Python)", "Go"]);
    expect(["a && b", "a & b", "a | b", "a; b", "a $B", "a `b`", "a > b", "a < b"].every(hasShellSigns)).toBe(true);
    expect(hasShellSigns("uvicorn main:app --workers=2")).toBe(false);
    expect([nextFolder("x\nLANJUT: org/api\n"), nextFolder("tidak LANJUT: x")]).toEqual(["org/api", ""]);
    expect(randomSecret()).not.toBe(randomSecret());
  });
});
