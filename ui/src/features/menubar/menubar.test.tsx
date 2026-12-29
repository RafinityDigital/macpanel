// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let role = "admin";
let answer: unknown;
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let refuse = "";

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  getRole: () => role,
  get: async (u: string) => {
    asked.push(u);
    if (u !== "/api/menubar") throw new Error(`mock: ${u}`);
    if (answer instanceof Error) throw answer;
    return structuredClone(answer);
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    if (refuse) throw new Error(refuse);
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), trackJob: (_id: number, _label: string, done: () => void) => done() }));

import { setLang, t } from "../../i18n";
import { clearSharedPolls } from "../../sharedPoll";
import MenubarCard from "./MenubarCard";
import MenubarOffer from "./MenubarOffer";
import type { Menubar } from "./model";

const mb = (o: Partial<Menubar> = {}): Menubar => ({ state: "none", version: "", here: true, offer: true, ...o });
const name = () => t("menubar.name");
const button = (key: "apps.install" | "apps.remove") => screen.queryByRole("button", { name: new RegExp(`^${t(key)}\\s*${name()}$`) });

beforeEach(() => {
  [role, refuse, asked, posts] = ["admin", "", [], []];
  answer = mb();
  clearSharedPolls();
  setLang("id");
});
afterEach(cleanup);

describe("card on the Apps page", () => {
  it.each([
    ["none", "Belum terpasang", true, false],
    ["foreign", "Nama sudah dipakai", false, false],
    ["off", "Tidak terbuka", false, true],
    ["on", "Berjalan", false, true],
  ] as const)("%s: says so and offers only what can be done", async (state, label, install, remove) => {
    answer = mb({ state, version: state === "on" ? "v1.10.0" : "" });
    render(<MenubarCard />);
    expect(await screen.findByText(label)).toBeTruthy();
    expect([!!button("apps.install"), !!button("apps.remove")]).toEqual([install, remove]);
  });

  it("tells somebody on another device where the icon appears", async () => {
    answer = mb({ here: false });
    render(<MenubarCard />);
    expect(await screen.findByText(/bukan di perangkat yang sedang Anda pakai/)).toBeTruthy();
    cleanup();
    clearSharedPolls();
    answer = mb({ here: true });
    render(<MenubarCard />);
    await screen.findByText("Belum terpasang");
    expect(screen.queryByText(/bukan di perangkat/)).toBeNull();
  });

  it("installs, and removes only after the word is typed", async () => {
    render(<MenubarCard />);
    await screen.findByText("Belum terpasang");
    answer = mb({ state: "on" });
    fireEvent.click(button("apps.install")!);
    await screen.findByText("Berjalan");
    expect(posts).toEqual([{ url: "/api/apps/menubar/install", body: {} }]);
    fireEvent.click(button("apps.remove")!);
    const box = within(screen.getByRole("dialog"));
    const go = box.getByRole("button", { name: t("apps.confirm.removeVerb") }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    fireEvent.change(box.getByRole("textbox"), { target: { value: "menubar" } });
    answer = mb({ state: "none", offer: false });
    fireEvent.click(go);
    await screen.findByText("Belum terpasang");
    expect(posts[1]).toEqual({ url: "/api/apps/menubar/remove", body: { confirm: "menubar" } });
  });

  it("says why when the panel refuses", async () => {
    refuse = "sedang dipakai";
    render(<MenubarCard />);
    await screen.findByText("Belum terpasang");
    fireEvent.click(button("apps.install")!);
    expect(await screen.findByText("sedang dipakai")).toBeTruthy();
  });
});

describe("offer on the Overview", () => {
  it("is closed for good on the server, and the focus does not get lost", async () => {
    render(<main id="main" tabIndex={-1}><MenubarOffer /></main>);
    const close = await screen.findByRole("button", { name: t("menubar.offer.close") });
    answer = mb({ offer: false });
    fireEvent.click(close);
    await waitFor(() => expect(screen.queryByText(t("menubar.offer.title"))).toBeNull());
    expect(posts).toEqual([{ url: "/api/menubar/offer", body: {} }]);
    expect(document.activeElement?.id).toBe("main");
  });

  it("installs", async () => {
    render(<MenubarOffer />);
    const go = await screen.findByRole("button", { name: t("apps.install") });
    answer = mb({ state: "on", offer: false });
    fireEvent.click(go);
    await waitFor(() => expect(screen.queryByText(t("menubar.offer.title"))).toBeNull());
    expect(posts).toEqual([{ url: "/api/apps/menubar/install", body: {} }]);
  });

  it.each([["it was closed or installed", mb({ offer: false })], ["the panel cannot tell", new Error("putus")]])("does not show when %s", async (_why, a) => {
    answer = a;
    const { container } = render(<MenubarOffer />);
    await waitFor(() => expect(asked).toHaveLength(1));
    expect(container.innerHTML).toBe("");
  });
});

it.each(["operator", "viewer"])("%s: neither is shown, and the panel is not asked", (r) => {
  role = r;
  const { container } = render(<><MenubarCard /><MenubarOffer /></>);
  expect(container.innerHTML).toBe("");
  expect(asked).toEqual([]);
});
