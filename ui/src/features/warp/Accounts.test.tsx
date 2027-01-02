// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { EgressSource } from "./egressModel";
import type { ProxyServer, ServerList } from "./serverModel";

let list: ServerList;
let fail: Record<string, unknown>;
const posts: { path: string; body: Record<string, unknown> }[] = [];
vi.mock("../../api", () => ({
  get: async () => list,
  post: async (path: string, body: Record<string, unknown>) => {
    posts.push({ path, body });
    if (fail[path]) { const e = fail[path]; delete fail[path]; throw e; }
    return path.endsWith("/delay") ? { ...list, servers: list.servers.map((s, i) => ({ ...s, ok: true, ms: 500 - i })) } : {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : "gagal"),
  fmtTime: (n: number) => `jam-${n}`,
}));

import AccountForm from "./AccountForm";
import EditConnection from "./EditConnection";
import ServerPicker, { SERVER_PAGE } from "./ServerPicker";

const sv = (i: number, o: Partial<ProxyServer> = {}): ProxyServer => ({ key: `k${i}`, name: `SG ${i}`, type: i % 2 ? "trojan" : "vless", host: "***.example.com", ms: null, ok: null, insecure: "", plain: false, blocked: false, ...o });
const SRC: EgressSource = { id: "akun", kind: "proxy", port: 40300, alive: true, running: true, installed: true, mode: "sub", count: 40, pick: "auto", updated: 5, usage: { used: 1024, total: 4096, expire: 4_000_000_000 }, skipped: { type: 3 }, tls: "verify" };
const LINK = "trojan://rahasia@a.example:443#SG";
const nameBox = () => screen.getByLabelText("Nama") as HTMLInputElement;
const box = () => screen.getByLabelText("Akun atau langganan") as HTMLTextAreaElement;
const go = () => screen.getByRole("button", { name: "Tambahkan dan sambungkan" }) as HTMLButtonElement;
const paste = (v: string) => fireEvent.change(box(), { target: { value: v } });

beforeEach(() => {
  setLang("id");
  fail = {};
  posts.length = 0;
  list = { id: "akun", pick: "auto", now: "k1", running: true, servers: Array.from({ length: 40 }, (_, i) => sv(i + 1)) };
});
afterEach(cleanup);

describe("AccountForm", () => {
  it("saves and then connects right away", async () => {
    const close = vi.fn();
    render(<AccountForm taken={[]} onClose={close} />);
    expect(go().disabled).toBe(true);
    paste(LINK);
    fireEvent.click(go());
    await waitFor(() => expect(close).toHaveBeenCalledWith({ tone: "ok", text: expect.stringContaining("tersambung") }));
    expect(posts).toEqual([{ path: "/api/egress/sources", body: { kind: "proxy", id: "sg", name: "SG", accounts: LINK, tls: "ask", allow_http: false } }, { path: "/api/egress/sg/start", body: {} }]);
  });

  it("a server that does not answer: saved, and the reason is given", async () => {
    fail["/api/egress/sg/start"] = new Error("server tidak menjawab");
    const close = vi.fn();
    render(<AccountForm taken={[]} onClose={close} />);
    paste(LINK);
    fireEvent.click(go());
    await waitFor(() => expect(close).toHaveBeenCalledWith({ tone: "bad", text: expect.stringMatching(/tersimpan, tetapi belum tersambung[^]*tidak menjawab/) }));
  });

  it("certificate: the check is never skipped without a choice, and the default is still to check", async () => {
    fail["/api/egress/sources"] = { data: { output: "lab: 1 dari 2 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan" } };
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste(LINK);
    fireEvent.click(go());
    const q = await screen.findByRole("radiogroup");
    expect(q.textContent).toContain("1 dari 2 server");
    const [verify, insecure] = within(q).getAllByRole("radio") as HTMLInputElement[];
    expect([verify.checked, insecure.checked]).toEqual([true, false]);
    fireEvent.click(insecure);
    paste(LINK + "x"); // other content: the earlier permission is not carried over
    expect(screen.queryByRole("radiogroup")).toBeNull();
    fireEvent.click(go());
    await waitFor(() => expect(posts.filter((p) => p.path === "/api/egress/sources").map((p) => p.body.tls)).toEqual(["ask", "ask"]));
  });

  it("explicit permission is sent as it is", async () => {
    fail["/api/egress/sources"] = { data: { output: "lab: 1 dari 1 server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan" } };
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste(LINK);
    fireEvent.click(go());
    fireEvent.click(within(await screen.findByRole("radiogroup")).getAllByRole("radio")[1]);
    fireEvent.click(go());
    await waitFor(() => expect(posts[1]?.body.tls).toBe("insecure"));
  });

  it("an http subscription is locked until it is agreed to", async () => {
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste("http://sub.example/x");
    expect(go().disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(go());
    await waitFor(() => expect(posts[0]?.body.allow_http).toBe(true));
  });

  it("the name is filled in from the account until it is changed by hand; random names and 'proxy' are never suggested", async () => {
    render(<AccountForm taken={["kantor"]} onClose={vi.fn()} />);
    paste(LINK);
    expect(nameBox().value).toBe("SG");
    paste("trojan://x@a.example:443#21b8603d");
    expect(nameBox().value).toBe("");
    fireEvent.change(nameBox(), { target: { value: "Kantor" } });
    paste(LINK);
    expect(nameBox().value).toBe("Kantor");
    fireEvent.click(go());
    await waitFor(() => expect(posts[0]?.body).toMatchObject({ id: "kantor-2", name: "Kantor" }));
  });

  it("an empty name is sent empty so that the panel uses the name from the subscription", async () => {
    render(<AccountForm taken={[]} onClose={vi.fn()} />);
    paste("https://sub.example/x");
    fireEvent.click(go());
    await waitFor(() => expect(posts[0]?.body).toMatchObject({ id: "akun", name: "" }));
  });
});

describe("ServerPicker", () => {
  const run = vi.fn(async (_k: string, call: () => Promise<unknown>) => { await call(); return true; });
  const reload = vi.fn(async () => undefined);
  const show = async (s: EgressSource = SRC) => {
    render(<ServerPicker s={s} busy="" run={run} reload={reload} />);
    await screen.findAllByText(list.servers[0].name);
  };
  const LINKS: EgressSource = { ...SRC, mode: "links", usage: {}, skipped: {} };
  const text = () => document.body.textContent!;

  it("one server: only facts, without automatic, list, choice, filter or test all", async () => {
    list.servers = [sv(1, { ms: 40, ok: true })];
    await show({ ...LINKS, count: 1 });
    for (const w of ["SG 1", "Trojan", "***.example.com", "40 ms"]) expect(text()).toContain(w);
    expect(text()).not.toMatch(/Otomatis|Manual|Pakai server|Uji jeda|Server di koneksi ini|Sedang dipakai/);
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["Ganti nama server", "Tambah server"]);
  });

  it("a spare server with an old failure: shows as being tested, then its new result appears by itself", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      list.servers = [sv(1, { ms: 67, ok: true }), sv(2, { ok: false, retest: true })];
      await show({ ...LINKS, count: 2 });
      expect(text()).toContain("Menguji");
      expect(text()).not.toContain("Tidak menjawab");
      list = { ...list, servers: [sv(1, { ms: 67, ok: true }), sv(2, { ms: 76, ok: true })] };
      await vi.advanceTimersByTimeAsync(6500);
      await screen.findByText("76 ms");
      expect(text()).not.toContain("Menguji");
    } finally {
      vi.useRealTimers();
    }
  });

  it("two servers: an explanation, how to choose, and one state per server; without search and filter", async () => {
    list.servers = [sv(1), sv(2)];
    await show({ ...LINKS, count: 2 });
    expect(screen.getByText("Server di koneksi ini (2)")).toBeTruthy();
    expect(screen.getByText(/hanya satu yang dipakai pada satu waktu/)).toBeTruthy();
    expect(text()).toMatch(/Otomatis\..*Sekarang: SG 1\./);
    expect(screen.queryByLabelText("Cari server")).toBeNull();
    expect(screen.queryByRole("group", { name: "Saring menurut jenis" })).toBeNull();
    const [a, b] = screen.getAllByRole("listitem");
    expect(a.textContent).toContain("Sedang dipakai");
    expect(within(a).queryByText("Pakai server ini")).toBeNull();
    expect(b.textContent).not.toContain("Sedang dipakai");
    expect(text()).not.toMatch(/Dipilih|Aktif|Siap|\bPilih\b/);
    fireEvent.click(within(b).getByRole("button", { name: "Pakai server SG 2" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/akun/pick", body: { server: "k2" } }]));
  });

  it("manual: names the locked server and the way back to automatic", async () => {
    Object.assign(list, { servers: [sv(1), sv(2)], pick: "k2", now: "k2" });
    await show({ ...LINKS, pick: "k2" });
    expect(text()).toMatch(/Manual\. *Selalu memakai SG 2/);
    fireEvent.click(screen.getByRole("button", { name: "Kembali ke otomatis" }));
    await waitFor(() => expect(posts[0].body).toEqual({ server: "auto" }));
  });

  it("a long list is split into pages and can be searched and filtered", async () => {
    await show();
    expect(screen.getAllByRole("listitem")).toHaveLength(SERVER_PAGE);
    const tabs = within(screen.getByRole("group", { name: "Saring menurut jenis" })).getAllByRole("button").map((b) => b.textContent!.replace(/\d+/, "").trim());
    expect(tabs).toEqual(["Semua", "Trojan", "VLESS"]);
    fireEvent.change(screen.getByLabelText("Cari server"), { target: { value: "SG 37" } });
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
  });

  it("shows the validity period, the quota and what was skipped", async () => {
    await show();
    expect(text()).toContain("jam-5");
    expect(text()).toContain("Berlaku sampai");
    expect(text()).toMatch(/3 server tidak dipakai\. Jenis akun/);
  });

  it("the delay test sorts from the fastest", async () => {
    await show();
    fireEvent.click(screen.getByRole("button", { name: "Uji jeda semua server" }));
    await waitFor(() => expect(screen.getAllByRole("listitem")[0].textContent).toContain("SG 40"));
  });

  it("stopped: the test is locked with a reason; a locked server is described as will be used; no server can be added to a subscription", async () => {
    Object.assign(list, { running: false, pick: "k2", servers: [sv(1), sv(2)] });
    await show({ ...SRC, running: false, alive: false });
    expect((screen.getByRole("button", { name: "Uji jeda semua server" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Jalankan koneksi ini/)).toBeTruthy();
    expect(screen.getByText("Akan dipakai")).toBeTruthy();
    expect(screen.queryByText("Sedang dipakai")).toBeNull();
    expect(screen.queryByRole("button", { name: "Tambah server" })).toBeNull();
  });

  it("a server with a refused address cannot be used; a certificate permission is always visible", async () => {
    list.servers = [sv(1, { blocked: true }), sv(2, { insecure: "allowed" }), sv(3, { insecure: "refused", plain: true })];
    list.now = "k2";
    await show({ ...SRC, tls: "insecure" });
    expect((screen.getByRole("button", { name: "Pakai server SG 1" }) as HTMLButtonElement).disabled).toBe(true);
    for (const r of [/Sertifikat tidak diperiksa\./, /tetap diperiksa\./, /Tanpa enkripsi/, /sesuai izin Anda/]) expect(text()).toMatch(r);
  });

  it("adding a server: tested first, a refusal shows in the dialog and the pasted text is not lost", async () => {
    list.servers = [sv(1)];
    await show({ ...LINKS, count: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Tambah server" }));
    const d = screen.getByRole("dialog");
    const box = within(d).getByLabelText("Akun server baru") as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: LINK } });
    fail["/api/egress/akun/servers"] = new Error("server tidak menjawab");
    fireEvent.click(within(d).getByRole("button", { name: "Uji dan tambahkan" }));
    expect(await within(d).findByText("server tidak menjawab")).toBeTruthy();
    expect(box.value).toBe(LINK);
    fireEvent.click(within(d).getByRole("button", { name: "Uji dan tambahkan" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts.at(-1)).toEqual({ path: "/api/egress/akun/servers", body: { op: "add", accounts: LINK, tls: "ask" } });
    expect(reload).toHaveBeenCalled();
  });

  it("renames and removes a server; removing takes two presses", async () => {
    list.servers = [sv(1), sv(2)];
    await show({ ...LINKS, count: 2 });
    fireEvent.click(screen.getByRole("button", { name: "Ubah server SG 2" }));
    fireEvent.change(screen.getByLabelText("Nama server"), { target: { value: "Rumah" } });
    fireEvent.click(screen.getByRole("button", { name: "Simpan" }));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/egress/akun/servers", body: { op: "rename", server: "k2", name: "Rumah" } }]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Ubah server SG 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Hapus server ini" }));
    expect(posts).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Ya, hapus server" }));
    await waitFor(() => expect(posts.at(-1)?.body).toEqual({ op: "remove", server: "k2" }));
  });
});

describe("EditConnection", () => {
  const open = (s: EgressSource, carrying = false) => {
    const close = vi.fn();
    render(<EditConnection s={s} carrying={carrying} onClose={close} onSaved={async () => undefined} />);
    return close;
  };
  const save = () => screen.getByRole("button", { name: "Simpan" }) as HTMLButtonElement;

  it("rename only: just the name is sent; the account field is empty and the account stays the same", async () => {
    const close = open({ ...SRC, label: "Lama" });
    expect(document.querySelector("textarea")!.value).toBe("");
    expect(save().disabled).toBe(true);
    fireEvent.change(nameBox(), { target: { value: "Baru" } });
    fireEvent.click(save());
    await waitFor(() => expect(close).toHaveBeenCalled());
    expect(posts).toEqual([{ path: "/api/egress/akun/edit", body: { name: "Baru" } }]);
  });

  it("new content refused: the dialog stays open with the reason; it says that the proxy is not turned off", async () => {
    fail["/api/egress/akun/edit"] = new Error("yang lama tetap dipakai");
    const close = open(SRC, true);
    expect(screen.getByRole("dialog").textContent).toMatch(/proxy tidak dimatikan/);
    fireEvent.change(document.querySelector("textarea")!, { target: { value: LINK } });
    fireEvent.click(save());
    expect(await screen.findByText("yang lama tetap dipakai")).toBeTruthy();
    expect(close).not.toHaveBeenCalled();
  });

  it("custom proxy: changing the address requires entering the login again or removing it; the old password is never shown", async () => {
    open({ id: "kantor", kind: "custom", port: 40200, alive: true, running: true, scheme: "http", host: "a.example", up_port: 1, login: true });
    expect((document.querySelector("input[type=password]") as HTMLInputElement).value).toBe("");
    fireEvent.change(screen.getByLabelText("Alamat host"), { target: { value: "b.example" } });
    expect(save().disabled).toBe(true);
    expect(document.getElementById(screen.getByLabelText("User proxy (opsional)").getAttribute("aria-describedby")!)!.textContent).toMatch(/^Wajib diisi\. .*Isi lagi user/);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(save());
    await waitFor(() => expect(posts[0].body).toEqual({ scheme: "http", host: "b.example", up_port: 1, no_login: true }));
  });

  it("Tor can only be renamed", () => {
    open({ id: "tor", kind: "tor", port: 40010, alive: true, running: true });
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
  });
});
