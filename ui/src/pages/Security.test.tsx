// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const row = (id: number, user: string) => ({ id, at: id, user, ip: "100.64.0.9", device: "tablet", browser: "Safari", os: "iPadOS" });
let rows: ReturnType<typeof row>[] = [];
let fail = false;
const posts: { u: string; b: unknown }[] = [];
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u === "/api/security/new-logins") return { rows };
    throw new Error("tidak dipakai di sini");
  },
  post: async (u: string, b: unknown) => {
    posts.push({ u, b });
    if (fail) throw new Error("sibuk");
    rows = [];
    return { ok: true };
  },
  getRole: () => "admin",
  errText: (e: unknown) => String(e),
  fmtTime: (n: number) => `t${n}`,
}));

import Security from "./Security";
import { setMe } from "../features/profile/avatar";
import { setLang } from "../i18n";

const card = () => document.querySelector(".sec-new") as HTMLElement;

beforeEach(() => { setLang("id"); setMe({ user: "admin" }); fail = false; posts.length = 0; });
afterEach(() => { cleanup(); setMe({ user: "" }); });

it("a new sign-in of your own: This was me, without the advice for other accounts", async () => {
  rows = [row(4, "admin")];
  render(<Security />);
  await waitFor(() => expect(card()).toBeTruthy());
  expect(card().textContent).not.toMatch(/akun lain/);
  fireEvent.click(screen.getByRole("button", { name: /^Ini saya/ }));
  await waitFor(() => expect(card()).toBeNull());
  expect(posts).toEqual([{ u: "/api/security/new-logins/ack", b: { id: 4 } }]);
});

it("a new sign-in of another account: its button is Recognized, and the advice points to Users", async () => {
  rows = [row(4, "admin"), row(5, "sari")];
  render(<Security />);
  await waitFor(() => expect(card()).toBeTruthy());
  expect([...card().querySelectorAll("li button")].map((b) => b.firstChild?.textContent)).toEqual(["Ini saya", "Dikenali"]);
  expect(card().querySelector('a[href="#/pengguna"]')?.textContent).toBe("Buka Pengguna");
});

it("marking fails: the message is in that card and the row can still be marked", async () => {
  fail = true;
  rows = [row(4, "admin")];
  render(<Security />);
  await waitFor(() => expect(card()).toBeTruthy());
  const btn = screen.getByRole("button", { name: /^Ini saya/ }) as HTMLButtonElement;
  fireEvent.click(btn);
  await waitFor(() => expect(card().textContent).toMatch(/sibuk/));
  await waitFor(() => expect(btn.disabled).toBe(false));
});
