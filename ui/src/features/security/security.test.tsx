// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { refreshAll } from "../../refresh";
import { t } from "../../i18n";

const posts: { path: string; body: unknown }[] = [];
let data: Record<string, unknown> = {};
let role = "admin";
vi.mock("../../api", () => ({
  get: async (p: string) => data[p.split("?")[0]],
  post: async (path: string, body: unknown) => {
    posts.push({ path, body });
    return { revoked: 2 };
  },
  getRole: () => role,
  errText: String,
  fmtTime: (n: number) => `T${n}`,
}));
import SessionsCard from "./SessionsCard";
import PanelAccessCard from "./PanelAccessCard";
import { AsViewer } from "../../readonly.testkit";

afterEach(() => {
  cleanup();
  posts.length = 0;
  role = "admin";
});

const sess = (o: Record<string, unknown>) => ({ id: 1, browser: "Chrome", os: "Linux", ip: "100.64.0.20", device: "laptop", created: 1, last_seen: 2, expires: 3, current: false, ...o });

describe("Active sessions card", () => {
  it("this session is marked and has no Sign out button; another session can be signed out after a confirmation", async () => {
    data = { "/api/me/sessions": { sessions: [sess({ id: 1, current: true }), sess({ id: 2, browser: "", os: "", ip: "192.168.1.9", device: "" })], tailnet_error: null, idle_minutes: 30 } };
    render(<SessionsCard />);
    await waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(2));
    const [mine, other] = [...document.querySelectorAll("tbody tr")];
    expect(mine.textContent).toMatch(/Perangkat ini|This device/);
    expect(mine.querySelector("button")).toBeNull();
    expect(other.textContent).toContain("-"); // unknown browser: not guessed
    expect(other.textContent).toContain("192.168.1.9");
    fireEvent.click(other.querySelector("button")!);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click([...dialog.querySelectorAll("button.btn-danger")][0]);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/me/sessions/revoke", body: { id: 2 } }]));
  });
  it("no other sessions: the button that signs all of them out does not show", async () => {
    data = { "/api/me/sessions": { sessions: [sess({ current: true })], tailnet_error: null, idle_minutes: 30 } };
    render(<SessionsCard />);
    await waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(1));
    expect(document.querySelector(".card-head button")).toBeNull();
  });
});

describe("time before the panel signs out by itself", () => {
  const sessions = (idle: number, extra: Record<string, unknown> = { idle_choices: [15, 30, 60, 240, 720] }) => ({ "/api/me/sessions": { sessions: [sess({ current: true })], tailnet_error: null, idle_minutes: idle, ...extra } });
  const pick = () => screen.queryByLabelText<HTMLSelectElement>("Keluar sendiri setelah");
  const save = () => screen.getByRole<HTMLButtonElement>("button", { name: "Simpan" });

  it("an admin chooses the time; the saved value shows right away in the description of the card", async () => {
    data = sessions(30);
    render(<SessionsCard />);
    await waitFor(() => expect(pick()).toBeTruthy());
    expect([...pick()!.options].map((o) => o.textContent)).toEqual(["15 menit", "30 menit", "1 jam", "4 jam", "12 jam"]);
    expect(pick()!.value).toBe("30");
    expect(save().disabled).toBe(true);
    fireEvent.change(pick()!, { target: { value: "60" } });
    data = sessions(60);
    fireEvent.click(save());
    await waitFor(() => expect(posts).toEqual([{ path: "/api/security/session-idle", body: { minutes: 60 } }]));
    await waitFor(() => expect(document.body.textContent).toMatch(/setelah 1 jam tidak disentuh/));
    expect(pick()!.value).toBe("60");
    expect(save().disabled).toBe(true);
  });
  it("an unsaved choice survives a refresh of the session list", async () => {
    data = sessions(30);
    render(<SessionsCard />);
    await waitFor(() => expect(pick()).toBeTruthy());
    fireEvent.change(pick()!, { target: { value: "240" } });
    await act(async () => { await refreshAll(); });
    expect(pick()!.value).toBe("240");
    expect(save().disabled).toBe(false);
  });
  it("12 hours: the description does not name the same limit twice", async () => {
    data = sessions(720);
    render(<SessionsCard />);
    await waitFor(() => expect(document.body.textContent).toMatch(/berakhir sendiri 12 jam sejak masuk/));
    expect(document.body.textContent).not.toMatch(/tidak disentuh atau/);
  });
  it("a read-only account cannot change it; a server without choices has no control; the time is still stated", async () => {
    role = "viewer";
    data = sessions(60);
    render(<AsViewer><SessionsCard /></AsViewer>);
    await waitFor(() => expect(document.body.textContent).toMatch(/setelah 1 jam tidak disentuh/));
    expect((pick() as HTMLSelectElement).disabled).toBe(true);
    cleanup();
    role = "admin";
    data = sessions(30, {});
    render(<SessionsCard />);
    await waitFor(() => expect(document.body.textContent).toMatch(/setelah 30 menit tidak disentuh/));
    expect(pick()).toBeNull();
  });
});

const dev = (o: Record<string, unknown>) => ({ name: "x", dns: "", os: "linux", ips: ["100.64.0.9"], online: true, self: false, allowed: false, partial: false, client: false, ...o });
const access = (o: Record<string, unknown> = {}) => ({
  mode: "devices",
  host: "panel.test",
  sha: "abc",
  exists: true,
  custom: 0,
  devices: [dev({ name: "mini", self: true, allowed: true, ips: ["100.64.0.10"] }), dev({ name: "laptop", allowed: true, client: true, ips: ["100.64.0.20"] }), dev({ name: "phone", ips: ["100.64.0.30"] })],
  others: [],
  client_ip: "100.64.0.20",
  client_device: "laptop",
  client_local: false,
  tailnet_error: null,
  backups: 0,
  ...o,
});
const box = (name: string) => [...document.querySelectorAll<HTMLLIElement>("li.sec-pick")].find((l) => l.textContent!.includes(name))!.querySelector("input")!;
const saveBtn = () => document.querySelector<HTMLButtonElement>(".sec-foot .btn-primary")!;

describe("Devices allowed to open the panel card", () => {
  it("the Mac mini is locked as checked; removing the device in use disables Save, with a reason", async () => {
    data = { "/api/security/panel-access": access() };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelectorAll("li.sec-pick").length).toBe(3));
    const miniRow = [...document.querySelectorAll("li.sec-pick")].find((l) => l.textContent!.includes("mini"))!;
    expect(miniRow.querySelector("input")).toBeNull(); // always allowed: a lock icon, not a checkbox
    expect(miniRow.textContent).toMatch(/Selalu diizinkan|Always allowed/);
    expect(saveBtn().disabled).toBe(true); // no changes yet
    fireEvent.click(box("phone"));
    expect(saveBtn().disabled).toBe(false);
    fireEvent.click(box("laptop"));
    expect(saveBtn().disabled).toBe(true);
    expect(document.querySelector(".sec-foot [role=status]")!.textContent).toMatch(/laptop/);
    fireEvent.click(box("laptop"));
    fireEvent.click(saveBtn());
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toMatch(/mini/);
    fireEvent.click(dialog.querySelector<HTMLButtonElement>(".btn-primary")!);
    await waitFor(() => expect(posts).toEqual([{ path: "/api/security/panel-access", body: { ips: ["100.64.0.20", "100.64.0.30"], sha: "abc", enable: false } }]));
  });
  it("an unsaved checkmark is not lost when the data is reloaded", async () => {
    data = { "/api/security/panel-access": access() };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelectorAll("li.sec-pick").length).toBe(3));
    fireEvent.click(box("phone"));
    data = { "/api/security/panel-access": access({ sha: "baru" }) };
    await act(async () => { await refreshAll(); });
    expect(box("phone").checked).toBe(true);
    expect(saveBtn().disabled).toBe(false);
    fireEvent.click(document.querySelector<HTMLButtonElement>(".sec-foot .row-end .btn:not(.btn-primary)")!); // Discard changes
    expect(box("phone").checked).toBe(false);
  });
  it("not enabled: an Enable button, all devices checked, and a clear warning", async () => {
    data = { "/api/security/panel-access": access({ mode: "tailnet", exists: false, sha: "", devices: access().devices.map((d) => ({ ...d, allowed: true })) }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(saveBtn()).toBeTruthy());
    expect(saveBtn().textContent).toMatch(/Aktifkan|Enable/);
    expect(saveBtn().disabled).toBe(false);
    expect(box("phone").checked).toBe(true);
    expect(document.body.textContent).toMatch(/Belum aktif|Not enabled/);
  });
  it("a Mac without Tailscale gets an explanation, not an error that asks to wait for something that will not come", async () => {
    data = { "/api/security/panel-access": access({ mode: "tailnet", devices: [], tailnet_error: "tailscale tidak ditemukan", no_tailscale: true }) };
    render(<PanelAccessCard />);
    expect(await screen.findByText(t("empty.notailscale.t"))).toBeTruthy();
    expect(document.querySelector(".alert-bad, .alert-warn")).toBeNull();
    expect(document.querySelector(".sec-foot")).toBeNull();
    expect(screen.getByRole("link", { name: t("empty.notailscale.a") }).getAttribute("href")).toBe("#/sistem/tailscale");
  });
  it("unreadable tailnet or unknown config: cannot be changed", async () => {
    data = { "/api/security/panel-access": access({ tailnet_error: "timeout" }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.querySelector("fieldset")).toBeTruthy());
    expect(document.querySelector<HTMLFieldSetElement>("fieldset")!.disabled).toBe(true);
    expect(document.querySelector(".sec-foot")).toBeNull();
    cleanup();
    data = { "/api/security/panel-access": access({ mode: "unknown" }) };
    render(<PanelAccessCard />);
    await waitFor(() => expect(document.body.textContent).toMatch(/Tidak dikenali|Not recognized/));
    expect(document.querySelector(".sec-foot")).toBeNull();
  });
});
