// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang, t } from "../i18n";

type Rt = { tool: string; version: string; default: boolean; pruned: boolean };
const rt = (tool: string, version: string, def = false, pruned = false): Rt => ({ tool, version, default: def, pruned });
let runtimes: Rt[] = [];
let engines: { id: string; installed: boolean; state: string }[] = [];
let php: { version: string; installed: boolean }[] = [];
const posts: [string, unknown][] = [];
let done: ((j: { status: string; output: string }) => void) | null = null;

vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/runtime") return { runtimes };
    if (u === "/api/services") return { services: engines };
    if (u === "/api/php") return { php };
    if (u === "/api/php/default") return { default: "", installed: php.filter((p) => p.installed).map((p) => p.version) };
    return {};
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { job: 1 }; },
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));
vi.mock("../jobs", async (orig) => ({ ...(await orig<typeof import("../jobs")>()), trackJob: (_: number, __: string, cb: typeof done) => { done = cb; } }));
vi.mock("../data", async (orig) => ({ ...(await orig<typeof import("../data")>()), useServices: () => ({ data: { services: engines } }) }));

import { APP_NAME, CloneModal, InstallModal, NAME, stagingName } from "./Installer";

const none = () => {};
const kind = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const nameBox = () => screen.getByLabelText("Nama situs") as HTMLInputElement;
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const go = (name = "Pasang") => screen.getByRole("button", { name }) as HTMLButtonElement;

beforeEach(() => {
  setLang("id");
  posts.length = 0;
  done = null;
  runtimes = [rt("go", "1.26.1", true), rt("go", "1.25.4"), rt("node", "24.22.3", true), rt("pnpm", "10.1.0", true)];
  engines = [{ id: "mariadb", installed: true, state: "running" }, { id: "mysql", installed: true, state: "stopped" }];
  php = [{ version: "8.4", installed: true }];
});
afterEach(cleanup);

describe("Quick install", () => {
  it("the name rules are the same as on the server: a site may start with a digit, an app may not", () => {
    const src = readFileSync("../internal/sites/install.go", "utf8");
    expect(/newSiteRE = regexp\.MustCompile\(`\^(.+?)\$`\)/.exec(src)![1]).toBe(NAME.replace("\\-", "-"));
    expect(src).toContain("appNameRE = regexp.MustCompile(`^[a-z][a-z0-9-]*$`)");
    for (const [n, site, app] of [["toko", true, true], ["a", true, true], ["1toko", true, false], ["toko-", false, false], ["-toko", false, false], ["a".repeat(30), true, true], ["a".repeat(31), false, false]] as const) {
      expect([n, new RegExp(`^(?:${NAME})$`, "v").test(n), new RegExp(`^(?:${APP_NAME})$`, "v").test(n)]).toEqual([n, site, app]);
    }
  });

  it("the Install button is never disabled without a reason: a wrong value is pointed out in its field", async () => {
    render(<InstallModal onClose={none} onDone={none} />);
    await screen.findByRole("option", { name: "8.4" });
    const said = (el: HTMLElement) => document.getElementById(el.getAttribute("aria-describedby")!)!.textContent;
    const bad = (el: HTMLElement) => el.getAttribute("aria-invalid") === "true";
    expect([go().disabled, said(go()), bad(nameBox())]).toEqual([true, "Belum lengkap: nama situs.", false]);
    type(nameBox(), "1toko");
    expect([go().disabled, bad(nameBox())]).toEqual([false, false]);
    kind("Go");
    expect([bad(nameBox()), said(nameBox())]).toEqual([true, t("ops.in.appNameTitle")]);
    expect([go().disabled, said(go())!.includes("nama situs yang benar")]).toEqual([true, true]);
    const port = screen.getByLabelText("Port (opsional)") as HTMLInputElement;
    for (const [v, ok] of [["1023", false], ["1024", true], ["3100", true], ["9999", true], ["10000", true], ["65535", true], ["65536", false], ["99999", false], ["80", false], ["", true]] as const) {
      type(port, v);
      fireEvent.blur(port);
      expect([v, !bad(port)]).toEqual([v, ok]);
    }
  });

  it("app: the default version is named, and what is sent matches the choice", async () => {
    render(<InstallModal onClose={none} onDone={none} />);
    kind("Go");
    await screen.findByRole("option", { name: "Default (1.26.1)" });
    type(nameBox(), "api");
    fireEvent.click(go());
    await waitFor(() => expect(posts).toEqual([["/api/installer", { kind: "go", name: "api" }]]));
  });

  it("what the server is sure to refuse is said before anything is filled in: a runtime, pnpm, or PHP is not installed", async () => {
    runtimes = [rt("node", "24.22.3", true), rt("python", "3.13.1", false, true)];
    php = [];
    render(<InstallModal onClose={none} onDone={none} />);
    expect(await screen.findByText(/Belum ada versi PHP yang terpasang/)).toBeTruthy();
    expect(go().disabled).toBe(true);
    kind("Go");
    expect(await screen.findByText(/^Go belum terpasang/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Buka Runtime" }).getAttribute("href")).toBe("#/runtime");
    kind("Python"); // the only version is waiting to be cleaned up
    expect(screen.getByText(/^Python belum terpasang/)).toBeTruthy();
    kind("Next.js");
    expect(screen.getByText(/^pnpm belum terpasang/)).toBeTruthy();
  });

  it("database: an engine that is not installed or is stopped cannot be chosen, and the reason is shown", async () => {
    engines = [{ id: "mariadb", installed: false, state: "not_installed" }, { id: "mysql", installed: true, state: "stopped" }];
    render(<InstallModal onClose={none} onDone={none} />);
    const db = screen.getByLabelText("Database") as HTMLSelectElement;
    expect(db.value).toBe("mysql");
    expect([...db.options].map((o) => [o.textContent, o.disabled])).toEqual([["MariaDB (port 3306) · Belum terpasang", true], ["MySQL (port 3307) · Berhenti", true]]);
    await screen.findByRole("option", { name: "8.4" });
  });

  it("the install fails: the reason in one sentence, not thousands of lines of Composer log", async () => {
    render(<InstallModal onClose={none} onDone={none} />);
    await screen.findByRole("option", { name: "8.4" });
    type(nameBox(), "toko");
    fireEvent.click(go());
    await waitFor(() => expect(done).toBeTruthy());
    const log = Array.from({ length: 900 }, (_, i) => `  - Installing vendor/paket-${i} (v1.0.${i})`).join("\n");
    act(() => done!({ status: "gagal", output: `== composer ==\n${log}\nlab: cakram penuh\ndibatalkan: folder dan database yang baru dibuat dibersihkan\n` }));
    const a = await screen.findByRole("alert");
    expect(a.textContent).toBe("Cakram penuh. Log lengkapnya ada di Pekerjaan.");
    expect(go().disabled).toBe(false); // can be tried again right away
  });
});

describe("Clone", () => {
  it("the suggested name is always valid and never the name of the source, however long that name is", () => {
    const sah = new RegExp(`^(?:${NAME})$`, "v");
    for (const src of ["toko", "a".repeat(22), `${"a".repeat(21)}-b`, "a".repeat(29), "a".repeat(30), "a".repeat(40), `${"a".repeat(22)}-staging`, "toko-staging"]) {
      const n = stagingName(src);
      expect([src, sah.test(n), n !== src]).toEqual([src, true, true]);
    }
    expect(stagingName("toko")).toBe("toko-staging");
  });

  it("the same name as the source is refused in its field, with a reason", async () => {
    render(<CloneModal src="toko" onClose={none} onDone={none} />);
    const box = within(screen.getByRole("dialog")).getByLabelText("Nama situs baru") as HTMLInputElement;
    expect(go("Kloning").disabled).toBe(false);
    type(box, "toko");
    fireEvent.blur(box);
    expect([box.getAttribute("aria-invalid"), go("Kloning").disabled]).toEqual(["true", true]);
    expect(document.getElementById(box.getAttribute("aria-describedby")!)!.textContent).toContain("berbeda dari toko");
    type(box, "toko-2"); // same prefix, different name
    expect([box.getAttribute("aria-invalid"), go("Kloning").disabled]).toEqual(["false", false]);
    fireEvent.click(go("Kloning"));
    await waitFor(() => expect(posts).toEqual([["/api/sites/toko/clone", { dst: "toko-2", with_db: true }]]));
  });

  it("what is turned off in the copy is said before the button is pressed", () => {
    const { rerender } = render(<CloneModal src="toko" onClose={none} onDone={none} />);
    const text = () => screen.getByRole("dialog").textContent!;
    for (const word of ["email", "pembayaran", "penyimpanan awan", "SMS", "dikosongkan di .env salinan", "situs asal tidak berubah", "EVENT", "WordPress"]) expect(text()).toContain(word);
    fireEvent.click(screen.getByRole("checkbox")); // without the contents of the database there are no schedules and no keys in it
    expect(text()).toContain("dikosongkan di .env salinan");
    expect(text()).not.toContain("EVENT");
    expect(text()).not.toContain("WordPress");
    fireEvent.click(screen.getByRole("checkbox"));
    rerender(<CloneModal src="toko" laravel onClose={none} onDone={none} />);
    expect(text()).toContain("EVENT");
    expect(text()).not.toContain("WordPress");
  });

  const clone = async (output: string, onDone = vi.fn()) => {
    render(<CloneModal src="toko" onClose={none} onDone={onDone} />);
    fireEvent.click(go(screen.getByRole("dialog").querySelector(".btn-primary")!.textContent!));
    await waitFor(() => expect(done).toBeTruthy());
    act(() => done!({ status: "ok", output }));
    return onDone;
  };
  const items = () => [...screen.getByRole("dialog").querySelectorAll("li")].map((x) => x.textContent);
  const CLONED = `== salin berkas (tanpa .git, node_modules, log) ==
OK: jadwal di database salinan (EVENT) mati: tagih, akhir bulan
OK: kunci layanan luar dikosongkan di .env: MAIL_PASSWORD, MIDTRANS_SERVER_KEY
OK: pengiriman email dimatikan di .env: MAIL_MAILER
OK: kunci layanan luar dikosongkan di .env.production: STRIPE_SECRET
PERINGATAN: kunci ini tidak dikenali kegunaannya dan masih aktif di .env: GOOGLE_CLIENT_SECRET, SENTRY_DSN. Periksa sebelum salinannya dipakai.
PERINGATAN: pengaturan database di .env.testing tidak diubah dan bisa masih menunjuk ke database SUMBER. Ubah dulu sebelum dipakai.
OK: toko dikloning ke toko-staging (~/MacPanel/wwwroot/toko-staging). Buka https://toko-staging.lab. PERINGATAN: database utama sudah dipisah, tetapi DB_LOG_DATABASE di .env masih menunjuk ke database SUMBER. Ubah dulu sebelum dipakai.
`;

  it("the result names every key that was emptied and what has to be looked at, and stays until it is closed", async () => {
    const onDone = await clone(CLONED);
    expect(screen.getByRole("dialog", { name: "Salinan toko-staging.lab siap" })).toBeTruthy();
    expect(items()).toEqual(["GOOGLE_CLIENT_SECRET", "SENTRY_DSN", "MAIL_PASSWORD", "MIDTRANS_SERVER_KEY", "STRIPE_SECRET", "MAIL_MAILER", "tagih", "akhir bulan"]);
    const text = screen.getByRole("dialog").textContent!;
    for (const part of ["dikosongkan di .env.production:", "masih aktif di .env,", "Pengaturan database di .env.testing", "DB_LOG_DATABASE"]) expect(text).toContain(part);
    expect(text.indexOf("Perlu Anda periksa")).toBeLessThan(text.indexOf("Dimatikan di salinan"));
    expect(screen.getByRole("link", { name: "Buka pengaturan .env" }).getAttribute("href")).toBe("#/website/toko-staging/env");
    expect(onDone).not.toHaveBeenCalled();
    const open = screen.getByRole("button", { name: "Buka salinan" });
    expect(document.activeElement).toBe(open);
    fireEvent.click(open);
    expect(onDone).toHaveBeenCalledWith("toko-staging");
  });

  it("the result is in the language of the panel, and only the names stay as they are", async () => {
    setLang("en");
    await clone(CLONED);
    const text = screen.getByRole("dialog").textContent!;
    expect(text).toContain("The copy toko-staging.lab is ready");
    expect(text).toContain("The main database is separate, but DB_LOG_DATABASE in .env still points to the SOURCE database");
    for (const id of ["PERINGATAN", "WARNING", "dikosongkan", "pengaturan", "Ubah dulu", "kunci"]) expect(text).not.toContain(id);
  });

  it("WordPress is told that its plugins still work; a site without keys does not get a link to nothing", async () => {
    await clone(`PERINGATAN: plugin email dan pembayaran WordPress masih aktif di salinan ini, karena kuncinya ada di database, dan jadwalnya bisa berjalan walau situsnya tidak Anda buka. Jeda situs ini sekarang, ganti nama folder wp-content/plugins supaya semua plugin mati, lalu aktifkan lagi. Langkah lengkapnya ada di panduan Website.
OK: toko dikloning ke toko-staging (~/x). Buka https://toko-staging.lab. Database kloning terpisah dari sumber (wp-config.php sudah diarahkan ke database baru). Tautan di dalam isi tulisan masih memakai alamat toko.lab.
`);
    const text = screen.getByRole("dialog").textContent!;
    for (const part of ["Plugin email dan pembayaran", "wp-content/plugins", "Tidak ada kunci layanan luar", "terpisah dari sumber"]) expect(text).toContain(part);
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/dokumen/02-website.md"]); // the steps, and no link to an .env that is not there
    expect(readFileSync("../docs/guide/02-website.md", "utf8")).toContain("**WordPress.**");
  });

  it("a clone that fails keeps the form, so that it can be tried again", async () => {
    render(<CloneModal src="toko" onClose={none} onDone={none} />);
    fireEvent.click(go("Kloning"));
    await waitFor(() => expect(done).toBeTruthy());
    act(() => done!({ status: "gagal", output: "macpanel: cakram penuh\n" }));
    expect((await screen.findByRole("alert")).textContent).toContain("Cakram penuh");
    expect(go("Kloning").disabled).toBe(false);
  });
});
