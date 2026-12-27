// @vitest-environment jsdom
// @vitest-environment-options { "url": "https://panel.lab/" }
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const status = {
  tld: "lab",
  old: null as string | null,
  sites: [{ name: "untung", kind: "managed", hosts: ["untung.lab"], wildcard: false, cert: true, cert_ours: true, system: false }],
  other_confs: [],
  compose_apps: ["gitea"],
  job_hits: ["job.nightly"],
  env_hits: [{ site: "app1", file: "app1/.env", key: "APP_URL" }],
  dns: { conf: true, ip: "100.64.0.1", tlds: ["lab"], resolver: { exists: true, managed_by_tailscale: false } },
  panel_origins: ["https://panel.lab"],
  recommended: ["lab", "test", "internal", "home.arpa"],
};
let cur = { ...status };
const posts: { path: string; body: Record<string, unknown> }[] = [];
let setReply: unknown = { output: 'OK: {"old":"lab","new":"test","backup":"/b","manual":[{"code":"tailscale_dns","tld":"test","ip":"100.64.0.1"},{"code":"relogin","host":"panel.test"}],"warn_certs":[],"panel_restart":true}' };
let setFail = "";
vi.mock("../../api", () => ({
  get: async () => cur,
  post: async (path: string, body: Record<string, unknown>) => {
    posts.push({ path, body });
    if (path === "/api/domain/check") return { ...cur, plan: { old: "lab", new: body.tld, sites: [{ name: "untung", to: [`untung.${body.tld}`] }] } };
    if (path === "/api/domain/set" && setFail) throw new Error(setFail);
    return setReply;
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
  fmtTime: (n: number) => String(n),
}));

import DomainSection from "./DomainSection";

const open = async () => {
  render(<DomainSection />);
  await waitFor(() => expect(screen.getByText(".lab", { selector: ".dom-now" })).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: /Ganti akhiran|Change suffix/ }));
};
const typeCustom = (v: string) => fireEvent.change(screen.getByPlaceholderText(/mis\. test|e\.g\. test/), { target: { value: v } });
const cont = () => screen.getByRole("button", { name: /^(Lanjut|Continue)$/ }) as HTMLButtonElement;

describe("DomainSection", () => {
  beforeEach(() => {
    cur = { ...status };
    posts.length = 0;
    setFail = "";
  });
  afterEach(cleanup);

  it("shows the current suffix, the number of sites, and the .env warning without values", async () => {
    render(<DomainSection />);
    await waitFor(() => expect(screen.getByText(".lab", { selector: ".dom-now" })).toBeTruthy());
    expect(screen.getByText(/1 (situs|sites)/)).toBeTruthy();
    expect(screen.getByText(/gitea/)).toBeTruthy();
    expect(screen.getByText("app1/.env · APP_URL")).toBeTruthy();
    expect(screen.getByText(/job\.nightly/)).toBeTruthy();
  });

  it("Continue is disabled for the same suffix, a refused one, or a risky one not yet accepted; enabled for recommended ones", async () => {
    await open();
    expect(cont().disabled).toBe(true);
    typeCustom("lab");
    expect(cont().disabled).toBe(true);
    for (const bad of ["dev", "local", "a b", "com"]) {
      typeCustom(bad);
      expect(cont().disabled, bad).toBe(true);
    }
    typeCustom("mycompany");
    expect(cont().disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(cont().disabled).toBe(false);
    typeCustom("corp");
    expect(cont().disabled, "the risk acceptance must be reset when the suffix changes").toBe(true);
    typeCustom("test");
    expect(cont().disabled).toBe(false);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("choosing a suggestion fills the field and marks the choice", async () => {
    await open();
    fireEvent.click(screen.getByRole("radio", { name: /\.internal/ }));
    expect((screen.getByPlaceholderText(/mis\. test|e\.g\. test/) as HTMLInputElement).value).toBe("internal");
    expect(screen.getByRole("radio", { name: /\.internal/ }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: /\.test/ }).getAttribute("aria-checked")).toBe("false");
  });

  it("full flow: review calls check, the confirmation must match exactly, the password is sent once and then cleared", async () => {
    await open();
    typeCustom("test");
    fireEvent.click(cont());
    await waitFor(() => expect(screen.getByText("untung.test")).toBeTruthy());
    expect(posts.map((p) => p.path)).toEqual(["/api/domain/check"]);
    expect(posts[0].body).toEqual({ tld: "test" });
    expect(screen.getByText(/Tailscale/)).toBeTruthy();
    fireEvent.click(cont());
    const apply = () => screen.getByRole("button", { name: /^(Terapkan|Apply)$/ }) as HTMLButtonElement;
    const typed = screen.getAllByRole("textbox")[0] as HTMLInputElement;
    const pw = document.querySelector('input[type="password"]') as HTMLInputElement;
    fireEvent.change(pw, { target: { value: "Rahasia-1" } });
    for (const x of ["", "tes", "TEST", " test"]) {
      fireEvent.change(typed, { target: { value: x } });
      expect(apply().disabled, `confirmation ${JSON.stringify(x)}`).toBe(true);
    }
    fireEvent.change(typed, { target: { value: "test" } });
    expect(apply().disabled).toBe(false);
    fireEvent.change(pw, { target: { value: "" } });
    expect(apply().disabled, "must be disabled without a password").toBe(true);
    fireEvent.change(pw, { target: { value: "Rahasia-1" } });
    fireEvent.click(apply());
    await waitFor(() => expect(screen.getByText(/berhasil diganti|Suffix changed/)).toBeTruthy());
    const set = posts.find((p) => p.path === "/api/domain/set")!;
    expect(set.body).toEqual({ tld: "test", confirm: "test", password: "Rahasia-1", accept_risk: false });
    expect(posts.filter((p) => p.path === "/api/domain/set").length).toBe(1);
    expect(screen.getByRole("link", { name: /panel\.test/ }).getAttribute("href")).toBe("https://panel.test");
    expect(document.querySelector('input[type="password"]')).toBeNull();
  });

  it("a risky suffix sends accept_risk=true", async () => {
    await open();
    typeCustom("mycompany");
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(cont());
    await waitFor(() => expect(screen.getByText("untung.mycompany")).toBeTruthy());
    fireEvent.click(cont());
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "mycompany" } });
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "Rahasia-1" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Terapkan|Apply)$/ }));
    await waitFor(() => expect(posts.some((p) => p.path === "/api/domain/set")).toBe(true));
    expect(posts.find((p) => p.path === "/api/domain/set")!.body.accept_risk).toBe(true);
  });

  it("a server failure is shown, the wizard stays open, no password is left on the screen", async () => {
    setFail = "password salah";
    await open();
    typeCustom("test");
    fireEvent.click(cont());
    await waitFor(() => expect(screen.getByText("untung.test")).toBeTruthy());
    fireEvent.click(cont());
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "test" } });
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "salah-1" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Terapkan|Apply)$/ }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("password salah"));
    expect((document.querySelector('input[type="password"]') as HTMLInputElement).value).toBe("");
    expect(screen.queryByText(/berhasil diganti|Suffix changed/)).toBeNull();
  });

  it("an unreadable result is reported, not taken as success", async () => {
    setReply = { output: "selesai tanpa baris hasil" };
    await open();
    typeCustom("test");
    fireEvent.click(cont());
    await waitFor(() => expect(screen.getByText("untung.test")).toBeTruthy());
    fireEvent.click(cont());
    fireEvent.change(screen.getAllByRole("textbox")[0], { target: { value: "test" } });
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "Rahasia-1" } });
    fireEvent.click(screen.getByRole("button", { name: /^(Terapkan|Apply)$/ }));
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.queryByText(/berhasil diganti|Suffix changed/)).toBeNull();
    setReply = { output: 'OK: {"old":"lab","new":"test","backup":"/b","manual":[],"warn_certs":[],"panel_restart":true}' };
  });

  it("during a migration: the Change button is gone, Finish and Roll back are shown and call the API", async () => {
    cur = { ...status, tld: "test", old: "lab" };
    render(<DomainSection />);
    await waitFor(() => expect(screen.getByText(/Migrasi belum selesai|Migration not finished/)).toBeTruthy());
    expect(screen.queryByRole("button", { name: /Ganti akhiran|Change suffix/ })).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: /Selesaikan|Finish/ })[0]);
    const pw = () => document.querySelector('input[type="password"]') as HTMLInputElement;
    const go = () => screen.getAllByRole("button", { name: /Selesaikan|Finish/ }).at(-1) as HTMLButtonElement;
    expect(go().disabled).toBe(true);
    fireEvent.change(pw(), { target: { value: "Rahasia-1" } });
    fireEvent.click(go());
    await waitFor(() => expect(posts.some((p) => p.path === "/api/domain/finish")).toBe(true));
    expect(posts.find((p) => p.path === "/api/domain/finish")!.body).toEqual({ password: "Rahasia-1" });
    await waitFor(() => expect(screen.getByText(/nama lama sudah dimatikan|old name is switched off/)).toBeTruthy());
    cleanup();
    posts.length = 0;
    cur = { ...status, tld: "test", old: "lab" };
    render(<DomainSection />);
    await waitFor(() => expect(screen.getByText(/Migrasi belum selesai|Migration not finished/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /Batalkan|Roll back/ }));
    fireEvent.change(pw(), { target: { value: "Rahasia-2" } });
    fireEvent.click(screen.getAllByRole("button", { name: /Batalkan|Roll back/ }).at(-1)!);
    await waitFor(() => expect(posts.some((p) => p.path === "/api/domain/rollback")).toBe(true));
    expect(posts[0].body).toEqual({ password: "Rahasia-2" });
  });

  it("each step moves the focus: the field, the list of steps, then the confirmation field", async () => {
    await open();
    expect(document.activeElement).toBe(screen.getByPlaceholderText(/mis\. test|e\.g\. test/));
    typeCustom("test");
    fireEvent.click(cont());
    await waitFor(() => expect(screen.getByText("untung.test")).toBeTruthy());
    // The focus moves in an effect, which can run a moment after the text is on the screen.
    await waitFor(() => expect(document.activeElement).toBe(document.querySelector(".dom-steps")));
    fireEvent.click(cont());
    await waitFor(() => expect(document.activeElement).toBe(screen.getAllByRole("textbox")[0]));
  });

  it("Finish from the old address: warned beforehand, and afterward there is a link to the new address that does not disappear by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      cur = { ...status, tld: "test", old: "lab" };
      render(<DomainSection />);
      await waitFor(() => expect(screen.getByText(/Migrasi belum selesai|Migration not finished/)).toBeTruthy());
      fireEvent.click(screen.getByRole("button", { name: /Selesaikan|Finish/ }));
      expect(screen.getByRole("dialog").textContent).toMatch(/panel\.lab.*panel\.test/);
      fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "Rahasia-1" } });
      cur = { ...status, tld: "test", old: null };
      fireEvent.click(screen.getAllByRole("button", { name: /Selesaikan|Finish/ }).at(-1)!);
      const link = await screen.findByRole("link", { name: /panel\.test/ });
      expect(link.getAttribute("href")).toBe("https://panel.test");
      await vi.advanceTimersByTimeAsync(120_000);
      expect(screen.queryByRole("link", { name: /panel\.test/ })).not.toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("Roll back from the old address does not threaten this address, and names what is kept", async () => {
    const before = setReply;
    setReply = { output: '  - dipertahankan\nOK: {"restored": 3, "kept": ["situs-baru", "gitea"], "tld": "lab", "panel_restart": true}' };
    cur = { ...status, tld: "test", old: "lab" };
    render(<DomainSection />);
    await waitFor(() => expect(screen.getByText(/Migrasi belum selesai|Migration not finished/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: /Batalkan|Roll back/ }));
    expect(screen.getByRole("dialog").textContent).not.toContain("panel.lab");
    fireEvent.change(document.querySelector('input[type="password"]')!, { target: { value: "Rahasia-2" } });
    fireEvent.click(screen.getAllByRole("button", { name: /Batalkan|Roll back/ }).at(-1)!);
    expect(await screen.findByText(/situs-baru, gitea/)).toBeTruthy();
    expect(document.activeElement?.textContent).toMatch(/situs-baru, gitea/);
    expect(screen.queryByRole("link")).toBeNull();
    setReply = before;
  });
});
