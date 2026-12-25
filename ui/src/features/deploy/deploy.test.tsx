// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let posts: { url: string; body: any }[] = [];
let onPost: (url: string) => unknown = () => ({});
let jobDone: ((j: { status: string; output: string }) => void) | null = null;

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return onPost(url);
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _label: string, done: (j: any) => void) => {
    jobDone = done;
  },
}));

import { setLang, t } from "../../i18n";
import Deploy from "../../pages/Deploy";

const git = { branch: "main", commit: "a1b2c3d x", dirty: false, remote: true, host: "github.com", path: "org/toko.git", ssh: true, deploy_key: false };
const steps = [
  { id: "git_pull", label: "git pull", on: true },
  { id: "composer_install", label: "composer install", on: false },
  { id: "artisan_queue_restart", label: "php artisan queue:restart", on: true },
];
const setup = (o: object = {}) => ({
  ready: false,
  build: true,
  steps: [
    { id: "env", state: "todo" },
    { id: "database", state: "todo", engine: "mysql", name: "toko" },
    { id: "migrate", state: "wait" },
  ],
  ...o,
});
const button = (key: string, v?: Record<string, number>) => screen.getByRole("button", { name: t(key, v) }) as HTMLButtonElement;
const click = (b: HTMLElement) => act(async () => void fireEvent.click(b));

beforeEach(() => {
  gets = {
    "/api/sites/toko/deploy": { dir: "/srv/www/toko", php: "8.4", laravel: true, steps, git },
    "/api/sites/toko/hook": { configured: false },
    "/api/sites/toko/laravel": setup(),
    "/api/services": { services: ["mariadb", "mysql", "pgsql"].map((id, i) => ({ id, label: id, state: "running", port: 3306 + i, installed: true })) },
    "/api/deploy/key": { exists: true, key: "ssh-ed25519 AAAAcontoh macpanel-deploy", own: false },
  };
  posts = [];
  onPost = () => ({ job: 1 });
  jobDone = null;
  setLang("id");
});
afterEach(cleanup);

const show = async () => {
  render(<Deploy name="toko" />);
  await screen.findByText(t("ops.dp.steps"));
  await act(async () => {});
};

it("the steps `lab` marks as on are ticked, for a run and for a new webhook", async () => {
  await show();
  await click(button("ops.dp.run", { n: 2 }));
  expect(posts).toEqual([{ url: "/api/sites/toko/deploy", body: { steps: ["git_pull", "artisan_queue_restart"] } }]);
  posts = [];
  await click(button("ops.wh.enable"));
  expect(posts[0].body.steps).toEqual(["git_pull", "artisan_queue_restart"]);
});

describe("Laravel setup", () => {
  it("starts from the engine in the project's .env, sends the one that was chosen, and reads the state again afterwards", async () => {
    await show();
    const engine = screen.getByLabelText(t("src.lv.engine")) as HTMLSelectElement;
    expect(engine.value).toBe("mysql");
    fireEvent.change(engine, { target: { value: "pgsql" } });
    await click(button("src.lv.run"));
    expect(posts).toEqual([{ url: "/api/sites/toko/laravel", body: { db: "pgsql" } }]);
    gets["/api/sites/toko/laravel"] = setup({ ready: true, steps: [{ id: "env", state: "done" }] });
    await act(async () => jobDone!({ status: "ok", output: "OK" }));
    await waitFor(() => expect(document.body.textContent).toContain(t("src.lv.ready")));
    expect(document.body.textContent).toContain(t("src.lv.build"));
    expect(screen.queryByRole("button", { name: t("src.lv.run") })).toBeNull();
  });

  it("does not ask for an engine when the owner already filled in a database", async () => {
    gets["/api/sites/toko/laravel"] = setup({ steps: [{ id: "database", state: "own", engine: "mysql", name: "produksi" }, { id: "migrate", state: "todo" }] });
    await show();
    expect(screen.queryByLabelText(t("src.lv.engine"))).toBeNull();
    await click(button("src.lv.run"));
    expect(posts[0].body).toEqual({});
  });

  it("says why the migrations of a database on another server are left alone", async () => {
    await show();
    expect(screen.queryByText(t("src.lv.away"))).toBeNull();
    cleanup();
    gets["/api/sites/toko/laravel"] = setup({ ready: true, steps: [{ id: "database", state: "own", engine: "mysql", name: "produksi" }, { id: "migrate", state: "own" }] });
    await show();
    expect(screen.getByText(t("src.lv.away"))).toBeTruthy();
  });

  it("without .env and .env.example the button is off and the way out is named", async () => {
    gets["/api/sites/toko/laravel"] = setup({ steps: [{ id: "env", state: "missing" }] });
    await show();
    expect(button("src.lv.run").disabled).toBe(true);
    expect(screen.getByText(t("src.lv.noEnv"))).toBeTruthy();
  });

  it("a failed step shows the reason and leaves the button ready for another try", async () => {
    await show();
    await click(button("src.lv.run"));
    expect(button("src.lv.running").disabled).toBe(true);
    await act(async () => jobDone!({ status: "gagal", output: "lab: berhenti di langkah 'composer'. Yang sudah selesai tidak diulang: perbaiki sebabnya, lalu jalankan lagi" }));
    await waitFor(() => expect(button("src.lv.run").disabled).toBe(false));
    expect(document.body.textContent).toContain("Berhenti di langkah 'composer'");
  });

  it("is not shown for other projects", async () => {
    gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: null, laravel: false, steps, git: null };
    await show();
    expect(screen.queryByText(t("src.lv.title"))).toBeNull();
  });
});

describe("deploy key card", () => {
  it("is only there for repositories reached over SSH", async () => {
    gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", laravel: false, steps, git: { ...git, ssh: false } };
    await show();
    expect(screen.queryByText(t("src.key.title"))).toBeNull();
  });

  it("moves the site to the deploy key once the key and the fingerprint are in place", async () => {
    onPost = (url) => (url === "/api/deploy/host/check" ? { host: "github.com", known: true, type: "ssh-ed25519", fingerprint: "SHA256:abc", official: true } : {});
    await show();
    expect(screen.getByText(t("src.use.account"))).toBeTruthy();
    await click(button("src.use.toDeploy"));
    await waitFor(() => expect(button("src.use.now").disabled).toBe(false));
    await click(button("src.use.now"));
    expect(posts.pop()).toEqual({ url: "/api/sites/toko/deploy/key", body: { use: "deploy" } });
    expect(await screen.findByText(t("src.use.savedDeploy"))).toBeTruthy();
  });

  it("asks for a new key when the one this site uses is gone after a reinstall", async () => {
    gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", laravel: false, steps, git: { ...git, deploy_key: true, key_lost: true } };
    gets["/api/deploy/key"] = { exists: false, key: "", own: false };
    onPost = (url) => {
      if (url === "/api/deploy/key") gets["/api/deploy/key"] = { exists: true, key: "ssh-ed25519 AAAAbaru macpanel-deploy", own: false };
      return url === "/api/deploy/host/check" ? { host: "github.com", known: true, type: "ssh-ed25519", fingerprint: "SHA256:abc", official: true } : {};
    };
    await show();
    expect(screen.getByText(t("src.use.lost"))).toBeTruthy();
    expect(button("src.use.now").disabled).toBe(true);
    await click(await screen.findByRole("button", { name: t("src.key.make") }));
    expect(await screen.findByText(/AAAAbaru/)).toBeTruthy();
    await waitFor(() => expect(button("src.use.now").disabled).toBe(false));
    await click(button("src.use.now"));
    expect(posts.pop()).toEqual({ url: "/api/sites/toko/deploy/key", body: { use: "deploy" } });
  });

  it("can go back to the account key", async () => {
    gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", laravel: false, steps, git: { ...git, deploy_key: true } };
    await show();
    await click(button("src.use.toAccount"));
    expect(posts).toEqual([{ url: "/api/sites/toko/deploy/key", body: { use: "account" } }]);
  });
});
