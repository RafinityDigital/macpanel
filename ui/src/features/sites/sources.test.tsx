// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let posts: { url: string; body: any }[] = [];
let onPost: (url: string, body: any) => unknown = () => ({});
let jobs: { id: number; done: (j: { status: string; output: string }) => void }[] = [];

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u] ?? gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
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
  trackJob: (id: number, _label: string, done: (j: any) => void) => void jobs.push({ id, done }),
}));

import { setLang, t } from "../../i18n";
import { AddSite } from "./AddSite";
import { RemoveSite } from "./RemoveSite";

const type = (el: Element, value: string) => fireEvent.change(el, { target: { value } });
const field = (key: string) => screen.getByLabelText(t(key)) as HTMLInputElement;
const button = (key: string) => screen.getByRole("button", { name: t(key) }) as HTMLButtonElement;
const submit = () => act(async () => void fireEvent.submit(document.querySelector("[role=dialog] form")!));
const settle = (i: number, status: string, output: string) => act(async () => jobs[i].done({ status, output }));
const folder = (o: object) => ({ path: "toko", dir: "/srv/www/toko", name: "toko", kind: "laravel", mode: "php", root: "public", roots: ["public", "."], need: "", php: "8.4", usable: true, ...o });
const KEY = "ssh-ed25519 AAAAcontoh macpanel-deploy";
const HOST = { host: "github.com", known: false, type: "ssh-ed25519", fingerprint: "SHA256:abc", official: true };
let done: unknown[][] = [];

beforeEach(() => {
  gets = {
    "/api/php": { php: [{ version: "8.3", installed: true }, { version: "8.4", installed: true }] },
    "/api/php/default": { default: "8.4", installed: ["8.3", "8.4"] },
    "/api/services": { services: [{ id: "mysql", label: "MySQL", state: "running", port: 3307, installed: true }] },
    "/api/sites/folders": { folders: [], more: 0, replaced: [] },
    "/api/deploy/key": { exists: true, key: KEY, own: false },
  };
  posts = [];
  jobs = [];
  done = [];
  onPost = () => ({});
  setLang("id");
});
afterEach(cleanup);

const open = async (source: string) => {
  const view = render(<AddSite onClose={() => done.push(["closed"])} onDone={(...a) => done.push(a)} />);
  await act(async () => void fireEvent.click(button(source)));
  return view;
};

describe("new folder", () => {
  it("a static site sends neither the PHP version nor the database picked while it was still PHP", async () => {
    await open("src.new");
    type(field("dev.col.name"), "Toko");
    type(field("dev.site.dbOpt"), "mysql");
    type(field("dev.site.kind"), "statis");
    await submit();
    expect(posts).toEqual([{ url: "/api/sites/new", body: { name: "toko" } }]);
    expect(done).toEqual([["toko", ""]]);
  });

  it("the folder that will be made is shown before anything is created", async () => {
    await open("src.new");
    type(field("dev.col.name"), "toko");
    expect(screen.getByRole("dialog").textContent).toContain("~/MacPanel/wwwroot/toko");
  });
});

describe("existing folder", () => {
  const pick = (path: string) => act(async () => type(field("src.f.pick"), path));
  const show = async (...rows: object[]) => {
    gets["/api/sites/folders"] = { folders: rows.map(folder), more: 0, replaced: [] };
    await open("src.folder");
    await screen.findByLabelText(t("src.f.pick"));
  };

  it("what was recognised is filled in and sent as is", async () => {
    await show({});
    await pick("toko");
    expect(field("dev.col.name").value).toBe("toko");
    await submit();
    expect(posts).toEqual([{ url: "/api/sites", body: { name: "toko", target: "/srv/www/toko/public", php: "8.4" } }]);
  });

  it("every recognised choice can be changed", async () => {
    await show({});
    await pick("toko");
    type(field("src.f.root"), ".");
    type(field("dev.site.phpVer"), "8.3");
    await submit();
    expect(posts[0].body).toEqual({ name: "toko", target: "/srv/www/toko", php: "8.3" });
  });

  it("a project that has to be built and a WordPress folder tell the server so", async () => {
    await show({ kind: "build", mode: "statis", root: "dist", roots: ["dist", "."], php: "" }, { path: "blog", dir: "/srv/www/blog", name: "blog", kind: "wordpress", root: ".", roots: ["."] });
    await pick("toko");
    await submit();
    expect(posts[0].body).toEqual({ name: "toko", target: "/srv/www/toko/dist", build: true });
    cleanup();
    posts = [];
    await open("src.folder");
    await screen.findByLabelText(t("src.f.pick"));
    await pick("blog");
    await submit();
    expect(posts[0].body).toEqual({ name: "blog", target: "/srv/www/blog", php: "8.4", wordpress: true });
  });

  it("a folder nginx cannot serve, or one that needs a PHP version that is missing, cannot be submitted and says why", async () => {
    await show({ usable: false }, { path: "baru", name: "baru", need: "^9.0", php: "" });
    await pick("toko");
    expect(screen.getByText(t("src.f.bad"))).toBeTruthy();
    expect(button("dev.site.create").disabled).toBe(true);
    await pick("baru");
    expect(screen.getByRole("dialog").textContent).toContain(t("src.f.phpNeed", { need: "^9.0" }));
    expect(button("dev.site.create").disabled).toBe(true);
  });

  it("a name typed by hand survives choosing another folder; a suggested one follows it", async () => {
    await show({}, { path: "blog", dir: "/srv/www/blog", name: "blog" });
    await pick("toko");
    await pick("blog");
    expect(field("dev.col.name").value).toBe("blog");
    type(field("dev.col.name"), "pilihan-saya");
    await pick("toko");
    expect(field("dev.col.name").value).toBe("pilihan-saya");
  });

  it("no folder left: says so, and a path can still be typed", async () => {
    await open("src.folder");
    expect(await screen.findByText(t("src.f.none.t"))).toBeTruthy();
    type(field("dev.site.folder"), "~/MacPanel/wwwroot/lain/public");
    type(field("dev.col.name"), "lain");
    await submit();
    expect(posts[0].body).toEqual({ name: "lain", target: "~/MacPanel/wwwroot/lain/public", php: "8.4" });
  });

  it("a deleted folder comes back and is then selected; deleting it for good asks for its name", async () => {
    gets["/api/sites/folders"] = { folders: [], more: 0, replaced: [{ id: "lama-20260101-000000", name: "lama", at: 1, kb: 2048 }] };
    onPost = () => ({ job: 7 });
    await open("src.folder");
    fireEvent.click(await screen.findByText(t("src.rep.restore"))); // by text: jsdom gives buttons in a closed <details> no name
    await waitFor(() => expect(jobs).toHaveLength(1));
    gets["/api/sites/folders"] = { folders: [folder({ path: "lama", dir: "/srv/www/lama", name: "lama" })], more: 0, replaced: [{ id: "lama-20250101-000000", name: "lama", at: 1, kb: 1 }] };
    await settle(0, "ok", "OK");
    await waitFor(() => expect(field("src.f.pick").value).toBe("lama"));
    expect(field("dev.col.name").value).toBe("lama");
    expect(posts).toEqual([{ url: "/api/sites/replaced", body: { id: "lama-20260101-000000", action: "restore" } }]);

    fireEvent.click(screen.getByText(t("src.rep.purge")));
    const ask = (await screen.findAllByRole("dialog")).pop()!;
    const go = within(ask).getByRole("button", { name: t("src.rep.purge") }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    type(within(ask).getByRole("textbox"), "lama");
    await act(async () => void fireEvent.click(go));
    expect(posts[1]).toEqual({ url: "/api/sites/replaced", body: { id: "lama-20250101-000000", action: "purge", confirm: "lama" } });
  });
});

describe("git repository", () => {
  it("a token in the address is called out and never sent", async () => {
    await open("src.git");
    type(field("src.g.url"), "https://ghp_RAHASIA@github.com/org/toko.git");
    expect(screen.getByText(t("src.g.secret"))).toBeTruthy();
    expect(button("src.g.clone").disabled).toBe(true);
    expect(posts).toEqual([]);
  });

  it("a public repository needs only its address; the name comes from it", async () => {
    onPost = () => ({ job: 1 });
    await open("src.git");
    type(field("src.g.url"), " git clone https://github.com/org/Toko.git ");
    expect(field("dev.col.name").value).toBe("toko");
    await submit();
    expect(posts).toEqual([{ url: "/api/sites/git", body: { name: "toko", url: "https://github.com/org/Toko.git" } }]);
    await settle(0, "ok", "OK: x");
    expect(done).toEqual([["toko", "", "git"]]);
  });

  it("a private repository waits for the key and the fingerprint", async () => {
    gets["/api/deploy/key"] = { exists: false, key: "", own: false };
    let host = HOST;
    onPost = (url) => {
      if (url === "/api/deploy/key") gets["/api/deploy/key"] = { exists: true, key: KEY, own: false };
      if (url === "/api/deploy/host/accept") host = { ...HOST, known: true };
      return url === "/api/deploy/host/check" ? host : {};
    };
    await open("src.git");
    await act(async () => type(field("src.g.url"), "git@github.com:org/toko.git"));
    expect(button("src.g.clone").disabled).toBe(true);
    await act(async () => void fireEvent.click(button("src.key.make")));
    expect(await screen.findByText(KEY)).toBeTruthy();
    expect(button("src.g.clone").disabled).toBe(true);
    await act(async () => void fireEvent.click(button("src.host.accept")));
    await waitFor(() => expect(button("src.g.clone").disabled).toBe(false));
    expect(posts.find((p) => p.url === "/api/deploy/host/accept")!.body).toEqual({ host: "github.com", fingerprint: "SHA256:abc" });
  });

  it("a fingerprint that differs from the published one cannot be accepted", async () => {
    onPost = () => ({ ...HOST, official: false });
    await open("src.git");
    await act(async () => type(field("src.g.url"), "git@github.com:org/toko.git"));
    expect(await screen.findByText(t("src.host.bad", { host: "github.com" }))).toBeTruthy();
    expect(screen.queryByRole("button", { name: t("src.host.accept") })).toBeNull();
  });

  it("a failed clone keeps the form and shows the reason, so the second try is one click", async () => {
    onPost = () => ({ job: 1 });
    await open("src.git");
    type(field("src.g.url"), "https://github.com/org/toko.git");
    await submit();
    expect(screen.getByRole("status").textContent).toBe(t("src.g.bg"));
    await settle(0, "gagal", "== klon repositori ==\nlab: klon gagal: server tidak menjawab; periksa sambungan internet");
    expect(screen.getByRole("dialog").textContent).toContain("server tidak menjawab");
    expect(done).toEqual([]);
    expect(button("src.g.clone").disabled).toBe(false);
  });

  it("code whose site type is not clear is not cloned again; its folder is selected under Existing folder instead", async () => {
    onPost = () => ({ job: 1 });
    await open("src.git");
    type(field("src.g.url"), "https://github.com/org/docs.git");
    await submit();
    gets["/api/sites/folders"] = { folders: [folder({ path: "docs", dir: "/srv/www/docs", name: "docs", kind: "unknown", mode: "", root: "", roots: ["."], php: "" })], more: 0, replaced: [] };
    await settle(0, "sebagian", "SEBAGIAN BERHASIL. Kodenya ada di ~/MacPanel/wwwroot/docs, situsnya belum dibuat: tidak ada index.php atau index.html yang dikenali. Tambah situs dengan sumber Folder yang ada");
    expect(screen.queryByRole("button", { name: t("src.g.clone") })).toBeNull();
    await act(async () => void fireEvent.click(button("src.g.toFolder")));
    expect(field("src.f.pick").value).toBe("docs");
    expect(screen.getByText(t("src.k.unknown.d"))).toBeTruthy();
    expect(posts).toHaveLength(1);
  });

  it("another address can be cloned after code whose site type is not clear", async () => {
    onPost = () => ({ job: 1 });
    await open("src.git");
    type(field("src.g.url"), "https://github.com/org/docs.git");
    await submit();
    await settle(0, "sebagian", "SEBAGIAN BERHASIL. Kodenya ada di ~/MacPanel/wwwroot/docs, situsnya belum dibuat");
    type(field("src.g.url"), "https://github.com/org/lain.git");
    expect(button("src.g.clone").disabled).toBe(false);
  });

  it("closing the dialog while the clone runs does not move the page when it finishes", async () => {
    onPost = () => ({ job: 1 });
    const view = await open("src.git");
    type(field("src.g.url"), "https://github.com/org/toko.git");
    await submit();
    view.unmount();
    await settle(0, "ok", "OK: x");
    expect(done).toEqual([]);
  });
});

describe("deleting a site", () => {
  const info = { dir: "/srv/www/toko", kb: 2048, ok: true, why: "", users: [], keep: true };
  const show = async (o: object) => {
    gets["/api/sites/toko/folder"] = { ...info, ...o };
    render(<RemoveSite name="toko" host="toko.lab" onClose={() => {}} onGone={() => done.push(["gone"])} />);
    await act(async () => {});
    type(screen.getByRole("textbox"), "toko");
  };

  it("the folder stays unless the box is ticked", async () => {
    await show({});
    expect((screen.getByRole("checkbox") as HTMLInputElement).checked).toBe(false);
    await act(async () => void fireEvent.click(button("dev.sd.rmSite")));
    expect(posts).toEqual([{ url: "/api/sites/toko/remove", body: { confirm: "toko" } }]);
    expect(done).toEqual([["gone"]]);
  });

  it.each([
    [true, "src.rm.keep", false],
    [false, "src.rm.noKeep", true],
  ])("ticked, room for a copy: %s", async (keep, text, permanent) => {
    onPost = () => ({ job: 3 });
    await show({ keep });
    fireEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByText(t(text))).toBeTruthy();
    await act(async () => void fireEvent.click(button("src.rm.verb")));
    expect(posts[0].body).toEqual({ confirm: "toko", folder: true, permanent });
    expect(done).toEqual([]);
    await settle(0, "ok", "OK");
    await waitFor(() => expect(done).toEqual([["gone"]]));
  });

  it("a folder something else still uses is not offered, and its users are named", async () => {
    await show({ ok: false, why: "used", users: ["api-lain", "worker antrean"] });
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getByRole("dialog").textContent).toContain("api-lain, worker antrean");
  });
});
