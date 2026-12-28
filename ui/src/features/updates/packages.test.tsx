// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang, t } from "../../i18n";
let replies: Record<string, unknown>;
let asked: string[];
let posts: [string, unknown][];
let role = "admin";
vi.mock("../../api", () => ({
  get: async (u: string) => { asked.push(u); const r = replies[u]; if (r === undefined) throw new Error(`no reply for ${u}`); return r; },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return {}; },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: (n: number) => `t${n}`,
  getRole: () => role,
}));

import PackagesCard from "./PackagesCard";
import SupportCard, { day, type SupportRow } from "./SupportCard";
import { fixText, summary, worstFirst, type PkgProject, type PkgRow } from "./packages";
import { AsViewer } from "../../readonly.testkit";

afterEach(cleanup);
beforeEach(() => {
  setLang("id");
  asked = [];
  posts = [];
  role = "admin";
});
const text = () => document.body.textContent ?? "";
const none = { all: null, near: null, closes: 0 };
const pkg = (name: string, more: Partial<PkgRow> = {}): PkgRow => ({ name, version: "1.0.0", dev: false, severity: "high", n: 1, to: none, fix: "none", holes: [{ severity: "high", title: `Hole in ${name}`, cve: "CVE-2026-1", link: "https://example.com/1" }], ...more });
const project = (path: string, rows: PkgRow[], more: Partial<PkgProject> = {}): PkgProject => ({ path, muted: false, checks: [{ tool: "composer", at: 5, rows, error: "" }], ...more });
const audit = (projects: PkgProject[], more = {}) => ({ at: 9, auto: true, projects, roots: ["~/www"], ...more });

it("the worst project comes first, silenced ones last, and development packages do not count as going to the server", () => {
  const a = project("~/a", [pkg("x", { severity: "critical", dev: true })]);
  const b = project("~/b", [pkg("x", { severity: "critical" }), pkg("y"), pkg("z", { severity: "low" })]);
  const c = project("~/c", [pkg("x")]);
  const d = { ...project("~/d", [pkg("x", { severity: "critical" }), pkg("y", { severity: "critical" })]), muted: true };
  expect([a, c, d, b].sort(worstFirst).map((p) => p.path)).toEqual(["~/b", "~/c", "~/a", "~/d"]);
  expect(summary(b, t)).toBe("1 kritis, 1 tinggi, 1 lainnya");
  expect(summary(a, t)).toBe("Hanya di paket pengembangan");
});

it("says which version closes the holes, and claims nothing that is not known", () => {
  const v = (version: string, above = false) => ({ version, above });
  const say = (more: Partial<PkgRow>) => fixText(pkg("x", { n: 36, ...more }), t);
  expect(say({ fix: "version", to: { all: v("12.77.0"), near: v("10.50.4"), closes: 1 } })).toBe("10.50.4 menutup 1 dari 36. Semua tertutup di 12.77.0.");
  expect(say({ fix: "version", to: { all: v("3.0.59", true), near: null, closes: 0 } })).toBe("Semua tertutup di versi setelah 3.0.59.");
  expect(say({ fix: "version", to: { all: null, near: v("1.2.0"), closes: 3 } })).toBe("1.2.0 menutup 3 dari 36. Sisanya belum ada perbaikannya.");
  expect(say({ fix: "none" })).toBe("Belum ada perbaikannya.");
  expect(say({ fix: "unknown" })).toBe("Versi perbaikannya tidak disebutkan.");
});

it("opens a project, shows its holes with a link to the report, and can stop the reminder", async () => {
  replies = { "/api/pkgs/audit": audit([project("~/www/toko", [pkg("a/core", { severity: "critical", n: 7 }), pkg("a/test", { dev: true })]), project("~/www/fine", [])]) };
  render(<PackagesCard />);
  await screen.findByText("1 paket dengan celah kritis ikut ke server.");
  expect(asked).toEqual(["/api/pkgs/audit"]);
  expect(text()).toContain("Tanpa celah yang diketahui: ~/www/fine.");
  fireEvent.click(screen.getByRole("button", { name: /Lihat celahnya\s*a\/core/, hidden: true }));
  const link = screen.getByRole("link", { name: /Hole in a\/core/, hidden: true });
  expect(link.getAttribute("href")).toBe("https://example.com/1");
  expect(link.getAttribute("rel")).toContain("noopener");
  expect(text()).toContain("6 celah lain tidak ditampilkan.");
  fireEvent.click(screen.getByRole("button", { name: /Jangan ingatkan/, hidden: true }));
  await waitFor(() => expect(posts).toEqual([["/api/pkgs/audit/mute", { path: "~/www/toko", on: true }]]));
});

it("a check that failed is never shown as clean", async () => {
  setLang("en");
  const why = "Composer tidak bisa memeriksa; periksa internet, lalu coba lagi";
  replies = { "/api/pkgs/audit": audit([{ path: "~/www/a", muted: false, checks: [{ tool: "composer", at: 0, rows: [], error: why }] }, { path: "~/www/b", muted: false, checks: [{ tool: "composer", at: 4, rows: [pkg("x")], error: why }] }]) };
  render(<PackagesCard />);
  await screen.findByText("~/www/a");
  expect(text()).toContain("Could not be checked");
  expect(text()).toContain("composer: Composer could not check; check the internet connection, then try again. This is the result of t4.");
  expect(text()).not.toContain("No known holes");
});

it("a project whose packages were not checked is not called clean", async () => {
  replies = { "/api/pkgs/audit": audit([{ path: "~/www/a", muted: false, checks: [{ tool: "npm", at: 4, rows: [], error: "", private: 85 }] }]) };
  render(<PackagesCard />);
  await screen.findByText("Sebagian tidak diperiksa");
  expect(text()).toContain("85 paket privat tidak diperiksa, karena namanya tidak dikirim keluar.");
  expect(text()).not.toContain("Tidak ada celah yang diketahui");
});

it("the first visit of an admin looks at once, a viewer never asks the package servers", async () => {
  replies = { "/api/pkgs/audit": audit([], { at: 0 }), "/api/pkgs/audit?fresh=1": audit([]) };
  render(<PackagesCard />);
  await screen.findByText("Belum ada proyek dengan berkas lock");
  expect(asked).toEqual(["/api/pkgs/audit", "/api/pkgs/audit?fresh=1"]);
  cleanup();
  asked = [];
  role = "viewer";
  render(<AsViewer><PackagesCard /></AsViewer>);
  await screen.findByText("Belum pernah diperiksa"); // not "there are no projects": nobody has looked
  expect(asked).toEqual(["/api/pkgs/audit"]);
  await waitFor(() => expect([...screen.getAllByRole("button"), screen.getByRole("switch")].every((b) => (b as HTMLButtonElement).disabled)).toBe(true));
});

it("the weekly check can be turned off, and the page says what is sent", async () => {
  replies = { "/api/pkgs/audit": audit([project("~/www/a", [])]) };
  render(<PackagesCard />);
  const sw = await screen.findByRole("switch", { name: "Periksa tiap minggu" });
  expect(text()).toContain("Kode dan .env tidak ikut.");
  fireEvent.click(sw);
  await waitFor(() => expect(posts).toEqual([["/api/pkgs/audit/auto", { on: false }]]));
});

const sup = (name: string, state: SupportRow["state"], more: Partial<SupportRow> = {}): SupportRow => ({ kind: "php", name, version: "8.2.1", cycle: "8.2", eol: "2026-12-31", support: "", state, days: 3, used: [], ...more });

it("support dates: what ends is on top, the rest is folded away, and server words are translated", async () => {
  setLang("en");
  replies = { "/api/support": { made: "2026-12-01", rows: [sup("Laravel", "ended", { kind: "laravel", eol: "2025-02-04", used: ["~/www/toko"] }), sup("PHP", "soon", { used: ["toko (dijeda)", ":default"] }), sup("MySQL", "ok", { kind: "mysql", cycle: "8.4", used: [":server"] }), sup("Go", "ok", { kind: "go", eol: "", days: null })] } };
  render(<SupportCard />);
  await screen.findByText("Ended", { selector: ".chip" });
  expect(text()).toContain(`Ended ${day("2025-02-04")}`);
  expect(text()).toContain("3 days left");
  expect(text()).toContain("Used by: toko (paused), the default in Terminal");
  const fold = screen.getByText("Still supported").closest("details")!;
  expect(within(fold).getByText("2 versions")).toBeTruthy();
  expect(fold.textContent).toContain("the server on this Mac");
  expect(fold.textContent).toContain("No end date announced yet");
  expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["#/runtime"]);
});

it("support dates: a date is the same day in every time zone", () => {
  expect(day("2026-12-31")).toContain("31");
  expect(day("2027-01-01")).toContain("2027");
});
