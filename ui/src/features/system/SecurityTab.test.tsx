// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

const posts: { path: string; body: unknown }[] = [];
const data: Record<string, unknown> = {};
let onPost: (path: string) => void = () => {};
vi.mock("../../api", async (orig) => ({
  ...(await orig<object>()),
  get: async (p: string) => {
    const v = data[p];
    if (v instanceof Error) throw v;
    return structuredClone(v);
  },
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    onPost(path);
    return {};
  },
}));

import { refreshAll } from "../../refresh";
import SecurityTab from "./SecurityTab";

const item = (o: Record<string, unknown>) => ({ key: "x:1", proc: "x", pid: 1, port: 1, bind: "*", scope: "all", system: false, lan_reachable: true, service: "", hidden: false, status: "flagged", ...o });
const helper = (o: Record<string, unknown> = {}) => ({ installed: true, reachable: true, version: 1, outdated: false, pf_enabled: true, active: [21118], pending: null, error: "", ...o });
const fw = (h: Record<string, unknown> = {}, ports = [{ port: 21118, mode: "tailnet" }]) => ({ helper: helper(h), rustdesk_legacy: false, ports, port_tertulis_diblokir: ports.map((p) => p.port), install_cmd: "macpanel firewall install", protected_any: [22], protected_none: [443], max_revert: 600 });
const opt = (value: string, is_default = false) => ({ value, is_default });

const card = (title: string) => screen.getByRole("heading", { level: 2, name: title }).closest<HTMLElement>("section")!;
const row = (name: string) => screen.getByText(name, { selector: "strong" }).closest("tr")!;

beforeEach(() => {
  posts.length = 0;
  onPost = () => {};
  data["/api/exposure"] = {
    now: { at: 1, lan_ip: "192.0.2.10", errors: [] }, stale: false, allowed: ["?:22"], defaults: ["?:22"], findings: 1, confirm_samples: 2, interval: 300, can_edit: true,
    items: [
      item({ key: "?:22", proc: "?", port: 22, bind: "?", hidden: true, service: "ssh", status: "allowed" }),
      item({ key: "mailpit:8025", proc: "mailpit", port: 8025 }),
      item({ key: "rustdesk:21118", proc: "RustDesk", port: 21118, pf_guarded: true, status: "guarded" }),
      item({ key: "redis:6379", proc: "redis", port: 6379, bind: "127.0.0.1", scope: "loopback", lan_reachable: null, status: "loopback" }),
    ],
  };
  data["/api/firewall"] = fw();
  data["/api/sys/security"] = { firewall: true, ssh: { password_auth: opt("no"), root_login: opt("no"), kbd_interactive: opt("no"), unreadable: [] } };
});
afterEach(cleanup);

describe("tab Firewall & port", () => {
  it("a port whose rule is in effect shows as Diblokir, SSH is listed without a block button", async () => {
    render(<SecurityTab />);
    await waitFor(() => expect(row("RustDesk").textContent).toContain("Diblokir"));
    await waitFor(() => expect(row("SSH").textContent).toContain("Login butuh kunci"));
    expect(row("SSH").textContent).toContain("Tidak ada aturan yang memblokirnya");
    expect(within(row("SSH")).queryByRole("button")).toBeNull();
    expect(within(row("RustDesk")).queryByRole("button")).toBeNull();
    expect(screen.getByText("1 layanan lain hanya bisa dibuka dari Mac ini")).toBeTruthy();
  });

  it("blocking from the LAN: a dialog, one request, the row changes to Diblokir and the result gets the focus", async () => {
    render(<SecurityTab />);
    const btn = await screen.findByRole("button", { name: "Blokir port 8025 dari jaringan rumah" });
    onPost = () => { data["/api/firewall"] = fw({ active: [8025, 21118] }, [{ port: 8025, mode: "tailnet" }, { port: 21118, mode: "tailnet" }]); };
    fireEvent.click(btn);
    const dlg = screen.getByRole("dialog");
    expect(dlg.textContent).toContain("mailpit");
    expect(posts).toEqual([]);
    fireEvent.click(within(dlg).getByRole("button", { name: "Blokir" }));
    await waitFor(() => expect(row("mailpit").textContent).toContain("Diblokir"));
    expect(posts).toEqual([{ path: "/api/firewall/rules", body: { port: 8025, mode: "tailnet", revert_after: 0 } }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement?.textContent).toContain("Port 8025 sekarang diblokir");
  });

  it("a failed block: the dialog stays open with the reason, the row does not change", async () => {
    render(<SecurityTab />);
    onPost = () => { throw new Error("helper menolak"); };
    fireEvent.click(await screen.findByRole("button", { name: "Blokir port 8025 dari jaringan rumah" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Blokir" }));
    expect((await screen.findByRole("alert")).textContent).toContain("helper menolak");
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(row("mailpit").textContent).toContain("Perlu perhatian");
  });

  it("the Pertahankan button stays and works even when every reload fails", async () => {
    data["/api/firewall"] = fw({ pending: { until: Date.now() / 1000 + 50 } });
    render(<SecurityTab />);
    const keep = await screen.findByRole("button", { name: "Pertahankan" });
    // at the very top of the tab: its time is limited, and on a phone the port card is far down
    expect(keep.compareDocumentPosition(document.querySelector(".card")!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(document.activeElement!.contains(keep)).toBe(true);
    for (const p of Object.keys(data)) data[p] = new Error("putus");
    await act(async () => { await refreshAll(); });
    expect(screen.getAllByRole("alert").length).toBeGreaterThanOrEqual(3); // all three cards report that loading failed
    fireEvent.click(screen.getByRole("button", { name: "Pertahankan" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/firewall/confirm", body: {} }]));
  });

  it("focus: one that was already waiting when the tab opens does not take it from the tab bar; a newly added one moves it to Pertahankan", async () => {
    const pending = fw({ pending: { until: Date.now() / 1000 + 50 } });
    const page = () => render(<><button>bilah</button><SecurityTab /></>);
    const bar = () => screen.getByRole("button", { name: "bilah" });
    data["/api/firewall"] = pending;
    page();
    bar().focus();
    await screen.findByRole("button", { name: "Pertahankan" });
    expect(document.activeElement).toBe(bar());
    cleanup();

    data["/api/firewall"] = fw();
    page();
    await screen.findByText("Port yang diblokir");
    await screen.findByRole("button", { name: /Tambah aturan/ });
    bar().focus();
    data["/api/firewall"] = pending;
    await act(async () => { await refreshAll(); });
    expect(document.activeElement!.contains(screen.getByRole("button", { name: "Pertahankan" }))).toBe(true);
  });

  it("Pertahankan: a second click is ignored, then the focus moves to the result because the button is gone", async () => {
    data["/api/firewall"] = fw({ pending: { until: Date.now() / 1000 + 50 } });
    render(<SecurityTab />);
    const keep = await screen.findByRole<HTMLButtonElement>("button", { name: "Pertahankan" });
    onPost = () => { data["/api/firewall"] = fw(); };
    keep.focus();
    fireEvent.click(keep);
    expect(keep.disabled).toBe(false);
    expect(keep.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(keep);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Pertahankan" })).toBeNull());
    expect(posts).toHaveLength(1);
    await waitFor(() => expect(document.activeElement?.className).toContain("ex-note"));
  });

  it("Cabut tanda is not disabled while waiting, and a second click does not send another request", async () => {
    render(<SecurityTab />);
    const b = await screen.findByRole<HTMLButtonElement>("button", { name: /^Cabut tanda/, hidden: true });
    fireEvent.click(b);
    expect(b.disabled).toBe(false);
    expect(b.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(b);
    await waitFor(() => expect(b.getAttribute("aria-disabled")).toBe("false"));
    expect(posts).toEqual([{ path: "/api/exposure/revoke", body: { entry: "?:22" } }]);
  });

  it("a rule that is not in effect names the next step", async () => {
    data["/api/firewall"] = fw({ active: [] }, [{ port: 21118, mode: "tailnet" }]);
    render(<SecurityTab />);
    await screen.findByText(/^Aturan bertanda Tidak berlaku/);
    expect(within(card("Port yang diblokir")).getByText("macpanel firewall install", { selector: "code" })).toBeTruthy(); // copyable, not in mid-sentence
  });

  it.each([
    ["the helper is not installed", { installed: false, reachable: false, active: [] }, /aktif setelah helper firewall terpasang/],
    ["pf is off", { pf_enabled: false }, /firewall paket macOS \(pf\) mati/],
  ])("the Blokir button does not disappear when %s: it is disabled, with the reason", async (_n, h, why) => {
    data["/api/firewall"] = fw(h, []);
    render(<SecurityTab />);
    const btn = await screen.findByRole<HTMLButtonElement>("button", { name: "Blokir port 8025 dari jaringan rumah" });
    expect(btn.disabled).toBe(true);
    expect(document.getElementById(btn.getAttribute("aria-describedby")!)!.textContent).toMatch(why);
    expect(within(row("SSH")).queryByRole("button")).toBeNull();
  });

  it("a block for all devices is always sent with an automatic revert after 60 seconds", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "8080" } });
    fireEvent.change(screen.getByLabelText("Blokir dari"), { target: { value: "none" } });
    expect(card("Port yang diblokir").textContent).toContain("60 detik");
    fireEvent.click(screen.getByRole("button", { name: "Blokir" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/firewall/rules", body: { port: 8080, mode: "none", revert_after: 60 } }]));
  });

  it("port 22 is refused in the form, and 443 may only be blocked from the home network", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    const go = () => screen.getByRole<HTMLButtonElement>("button", { name: "Blokir" });
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "22" } });
    expect(go().disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "443" } });
    expect(go().disabled).toBe(false);
    fireEvent.change(screen.getByLabelText("Blokir dari"), { target: { value: "none" } });
    expect(go().disabled).toBe(true);
  });

  it("the SSH status could not be read: the other two cards still show", async () => {
    data["/api/sys/security"] = new Error("gagal baca");
    render(<SecurityTab />);
    await waitFor(() => expect(row("mailpit")).toBeTruthy());
    expect(within(card("Login SSH")).getByRole("alert")).toBeTruthy();
    expect(row("SSH").textContent).not.toContain("kunci"); // unknown, so it promises nothing
  });

  it("SSH off: the card says so, and 'Allowed' does not get a danger tone", async () => {
    data["/api/sys/security"] = { firewall: true, ssh: { password_auth: opt("yes", true), root_login: opt("no"), kbd_interactive: opt("yes", true), unreadable: [] } };
    const v = data["/api/exposure"] as { items: { port: number }[] };
    v.items = v.items.filter((i) => i.port !== 22);
    render(<SecurityTab />);
    await waitFor(() => expect(card("Login SSH").textContent).toContain("SSH mati"));
    expect(card("Login SSH").querySelector(".chip-bad")).toBeNull();
    expect(card("Login SSH").textContent).not.toContain("menentukan siapa yang bisa masuk");
  });

  it.each([
    ["nothing was checked yet", { now: null, items: [] }],
    ["the check is old", { stale: true, items: [] }],
    ["the address cannot be read", { now: { at: 1, lan_ip: null, errors: [] }, items: [] }],
  ])("SSH is not reported as off when %s", async (_n, over) => {
    data["/api/sys/security"] = { firewall: true, ssh: { password_auth: opt("yes", true), root_login: opt("no"), kbd_interactive: opt("no"), unreadable: [] } };
    data["/api/exposure"] = { ...(data["/api/exposure"] as object), ...over };
    render(<SecurityTab />);
    await waitFor(() => expect(card("Login SSH").textContent).toContain("Baris di bawah menentukan"));
    expect(card("Login SSH").querySelector(".chip-bad")).toBeTruthy();
  });

  it("entries marked as intended are shown by name, not as '?:22', and have a section of their own", async () => {
    render(<SecurityTab />);
    const revoke = await screen.findByRole("button", { name: /^Cabut tanda\s*SSH port 22$/ });
    expect(revoke.closest("details")!.querySelector("summary")!.textContent).toContain("Yang ditandai wajar");
    expect(document.body.textContent).not.toContain("?:22");
    fireEvent.click(revoke);
    await screen.findByText("SSH port 22 tidak lagi ditandai wajar.");
    expect(posts).toEqual([{ path: "/api/exposure/revoke", body: { entry: "?:22" } }]);
  });

  it("an outdated helper can be reinstalled from the panel, not only through Terminal", async () => {
    data["/api/firewall"] = fw({ outdated: true });
    render(<SecurityTab />);
    fireEvent.change(await screen.findByLabelText("Kata sandi login Mac"), { target: { value: "rahasia" } });
    fireEvent.click(screen.getByRole("button", { name: "Pasang ulang helper" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/firewall/install", body: { password: "rahasia" } }]));
  });

  it("a port that already has a rule: the same choice is refused, another choice says that the rule is replaced", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    const go = () => screen.getByRole<HTMLButtonElement>("button", { name: "Blokir" });
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "21118" } });
    expect(go().disabled).toBe(true);
    fireEvent.blur(screen.getByLabelText("Port"));
    expect(card("Port yang diblokir").textContent).toContain("Port 21118 sudah diblokir dengan pilihan ini.");
    fireEvent.change(screen.getByLabelText("Blokir dari"), { target: { value: "none" } });
    expect(go().disabled).toBe(false);
    expect(card("Port yang diblokir").textContent).toContain("menggantikannya");
  });

  it("a rule that is written but not in effect may be sent again", async () => {
    data["/api/firewall"] = fw({ active: [] });
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Tambah aturan" }));
    fireEvent.change(screen.getByLabelText("Port"), { target: { value: "21118" } });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Blokir" }).disabled).toBe(false);
  });

  it("removing a rule: the result gets the focus because the row is gone", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^Hapus aturan\s*21118$/ }));
    const dlg = screen.getByRole("dialog");
    fireEvent.change(within(dlg).getByRole("textbox"), { target: { value: "21118" } });
    onPost = () => { data["/api/firewall"] = fw({ active: [] }, []); };
    fireEvent.click(within(dlg).getByRole("button", { name: "Hapus aturan" }));
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Aturan port 21118 dihapus."));
  });

  it("removing the helper: the dialog names the ports that open up again", async () => {
    render(<SecurityTab />);
    fireEvent.click(await screen.findByRole("button", { name: "Hapus helper dan semua aturan" }));
    expect(screen.getByRole("dialog").textContent).toContain("Port yang terbuka lagi ke jaringan rumah: 21118.");
    expect(screen.getByRole("dialog").textContent).not.toContain("RustDesk");
  });
});
