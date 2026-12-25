// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { DnsLock } from "./lockModel";

const ME = "100.64.0.9";
const OPEN: DnsLock = { state: "open", version: "", brew: "2.93", tailnet: ME, update: [], plan: { tlds: ["lab"], answer: ME, listen: ["127.0.0.1", ME], servers: ["127.0.0.1#5053", "1.1.1.1#53"] }, old_address: "", problem: "" };
const LOCKED: DnsLock = { ...OPEN, state: "locked", version: "2.93", old_address: ME };
let lock: DnsLock;
let after: DnsLock | null;
let fail = "";
const posts: { path: string; body: unknown }[] = [];
vi.mock("../../api", () => ({
  get: async () => lock,
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    if (fail) throw new Error(fail);
    if (after) lock = after;
    return {};
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import DnsLockCard, { toLockCard } from "./DnsLock";

const reloaded = vi.fn(async () => undefined);
const show = async (d: DnsLock) => {
  lock = d;
  render(<DnsLockCard onChange={reloaded} />);
  await waitFor(() => expect(document.querySelector(".chip")).toBeTruthy());
};
const btn = (name: string) => screen.getByRole("button", { name });
const chip = () => document.querySelector(".chip")!.textContent;
const pw = () => document.querySelector<HTMLInputElement>("input[type=password]");
const type = (v: string) => fireEvent.change(pw()!, { target: { value: v } });
const text = () => document.body.textContent!;

describe("dnsmasq files card", () => {
  beforeEach(() => { setLang("id"); after = null; fail = ""; posts.length = 0; reloaded.mockClear(); });
  afterEach(() => { cleanup(); setLang("id"); });

  it("not locked: says why it matters, shows what will be answered, and sends the password once", async () => {
    after = LOCKED;
    await show(OPEN);
    expect(chip()).toBe("Belum dikunci");
    expect(text()).toMatch(/berjalan sebagai root.*Program apa pun di akun Anda bisa mengubahnya/);
    expect(pw()).toBeNull();
    fireEvent.click(btn("Kunci berkasnya"));
    const row = (name: string) => screen.getByText(name).closest("li")!.textContent;
    expect(row("Nama")).toContain("*.lab");
    expect(row("Dijawab dengan")).toContain(ME);
    expect(screen.getByLabelText<HTMLInputElement>("Jawab juga perangkat Tailscale").checked).toBe(true);
    expect(row("Nama internet diteruskan ke")).toContain("127.0.0.1#5053, 1.1.1.1#53");
    expect(text()).toMatch(/Nama \.lab dan nama internet tidak terjawab beberapa detik.*dikembalikan seperti semula/);
    expect(btn("Kunci berkasnya")).toHaveProperty("disabled", true);
    type("sandi");
    fireEvent.click(btn("Kunci berkasnya"));
    expect(pw()!.value).toBe("");
    expect(await screen.findByText("Berkas dnsmasq terkunci dan jawabannya sudah diuji.")).toBeTruthy();
    expect(posts).toEqual([{ path: "/api/dns/lock", body: { password: "sandi", reach: "" } }]);
    expect(chip()).toBe("Terkunci");
    expect(pw()).toBeNull();
    expect(reloaded).toHaveBeenCalled();
  });

  it("a failure is explained and the form stays, without the old password", async () => {
    fail = "sesudah diganti, dnsmasq tidak menjawab *.lab (127.0.0.1); semuanya dikembalikan seperti semula";
    await show(OPEN);
    fireEvent.click(btn("Kunci berkasnya"));
    type("x");
    fireEvent.click(btn("Kunci berkasnya"));
    expect(await screen.findByText(fail)).toBeTruthy();
    expect(pw()!.value).toBe("");
    expect(chip()).toBe("Belum dikunci");
  });

  it("other devices are only added or dropped when the box is changed", async () => {
    await show({ ...OPEN, plan: { tlds: ["lab"], answer: "127.0.0.1", listen: ["127.0.0.1"], servers: [] } });
    fireEvent.click(btn("Kunci berkasnya"));
    const box = screen.getByLabelText<HTMLInputElement>("Jawab juga perangkat Tailscale");
    const answer = () => screen.getByText("Dijawab dengan").closest("li")!.textContent;
    expect(box.checked).toBe(false);
    expect(answer()).toContain("127.0.0.1");
    expect(screen.queryByText("Nama internet diteruskan ke")).toBeNull();
    expect(text()).toMatch(/Nama \.lab tidak terjawab beberapa detik/);
    fireEvent.click(box);
    expect(answer()).toContain(ME);
    type("x");
    fireEvent.click(btn("Kunci berkasnya"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/dns/lock", body: { password: "x", reach: "tailnet" } }]));
  });

  it("without Tailscale there is no box to tick", async () => {
    await show({ ...OPEN, tailnet: "", plan: { tlds: ["lab"], answer: "127.0.0.1", listen: ["127.0.0.1"], servers: [] } });
    fireEvent.click(btn("Kunci berkasnya"));
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("locked: calm, and only the Tailscale choice can still be changed", async () => {
    await show(LOCKED);
    expect(chip()).toBe("Terkunci");
    expect(document.querySelector(".alert")).toBeNull();
    fireEvent.click(btn("Ubah siapa yang dijawab"));
    type("x");
    expect(btn("Ubah siapa yang dijawab")).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(btn("Ubah siapa yang dijawab")).toHaveProperty("disabled", false);
    fireEvent.click(btn("Ubah siapa yang dijawab"));
    await waitFor(() => expect(posts).toEqual([{ path: "/api/dns/lock", body: { password: "x", reach: "local" } }]));
  });

  it("locked without Tailscale: nothing left to choose", async () => {
    await show({ ...LOCKED, tailnet: "", plan: { tlds: ["lab"], answer: "127.0.0.1", listen: ["127.0.0.1"], servers: [] } });
    expect(screen.queryByRole("button", { name: "Ubah siapa yang dijawab" })).toBeNull();
  });

  it("every reason to update is a sentence with its values, in both languages", async () => {
    const d: DnsLock = { ...LOCKED, brew: "2.94", tailnet: "100.64.0.8", update: ["address", "silent", "suffix", "old", "version", "script"] };
    for (const lang of ["id", "en"] as const) {
      setLang(lang);
      await show(d);
      const notes = [...document.querySelectorAll(".alert")].map((x) => x.textContent!);
      expect(notes).toHaveLength(6);
      expect(notes[0]).toContain("100.64.0.8");
      expect(notes[0]).toContain(ME);
      expect(notes[4]).toMatch(/2\.94.*2\.93/);
      expect(notes.join(" ")).not.toMatch(/\{|undefined|system\./);
      expect(chip()).toBe(lang === "id" ? "Perlu diperbarui" : "Needs an update");
      expect(btn(lang === "id" ? "Perbarui" : "Update")).toBeTruthy();
      cleanup();
    }
  });

  it("a configuration MacPanel does not know: the line is named and there is no button that would fail", async () => {
    setLang("en");
    await show({ ...OPEN, plan: null, problem: "konfigurasi dnsmasq Anda berisi baris yang tidak dikenal MacPanel, jadi tidak ada yang diubah: dnsmasq.conf:9: dhcp-range=x. Hapus baris itu bila tidak dipakai, atau tetap pakai cara lama" });
    expect(document.querySelector(".alert")!.textContent).toMatch(/has a line MacPanel does not know.*dnsmasq\.conf:9: dhcp-range=x/);
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("going back asks for the password and says what it means", async () => {
    after = OPEN;
    await show(LOCKED);
    const fold = screen.getByText("Kembali ke cara Homebrew").closest("details")!;
    expect(fold.open).toBe(false);
    expect(fold.textContent).toMatch(/bisa diubah program apa pun di akun Anda/);
    fireEvent.click(within(fold).getByRole("button", { name: "Kembalikan", hidden: true }));
    type("sandi");
    fireEvent.click(within(fold).getByRole("button", { name: "Kembalikan", hidden: true }));
    expect(await screen.findByText("dnsmasq kembali memakai layanan Homebrew.")).toBeTruthy();
    expect(posts).toEqual([{ path: "/api/dns/unlock", body: { password: "sandi" } }]);
    expect(chip()).toBe("Belum dikunci");
  });

  it("not started yet: one button starts it", async () => {
    await show({ ...OPEN, state: "absent" });
    expect(chip()).toBe("Belum dijalankan");
    fireEvent.click(btn("Jalankan dnsmasq"));
    expect(text()).not.toMatch(/tidak terjawab beberapa detik/);
  });

  it("focus follows: into the form, back to the button on cancel, and to the card from a repair step", async () => {
    await show(OPEN);
    fireEvent.click(btn("Kunci berkasnya"));
    expect(document.activeElement).toBe(pw());
    fireEvent.click(btn("Batal"));
    expect(document.activeElement).toBe(btn("Kunci berkasnya"));
    toLockCard();
    expect(document.activeElement?.textContent).toContain("Berkas dnsmasq");
  });
});
