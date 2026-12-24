// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

let gets: Record<string, unknown> = {};

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async () => {
    throw new Error("GALAT-AKSI");
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));

import { setLang, t } from "../../i18n";
import Deploy from "../../pages/Deploy";
import RedisBrowser from "../../pages/RedisBrowser";
import { AuthUsers } from "../sites/AuthUsers";
import { BAD_MS } from "../ui/useExpire";

// Keluhan pemilik: galat satu aksi tetap menempel di halaman sampai dimuat ulang.
beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  gets = {};
  setLang("id");
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const gone = async () => {
  expect(await screen.findByText("GALAT-AKSI")).toBeTruthy();
  await act(async () => {}); // useExpire memasang jamnya di efek; tanpa ini waktunya bisa dimajukan sebelum jamnya ada
  await act(async () => { vi.advanceTimersByTime(BAD_MS + 100); });
  expect(screen.queryByText("GALAT-AKSI")).toBeNull();
};

it("Redis: galat melihat nilai hilang sendiri", async () => {
  gets["/api/redis/info"] = { dbsize: 1, used_memory: "1.00M", maxmemory: "0B" };
  gets["/api/redis/scan"] = { keys: [{ key: "a", type: "string", ttl: -1 }], more: false };
  render(<RedisBrowser />);
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${t("db.rd.view")}`) }));
  await gone();
});

it("Deploy: galat menjalankan langkah hilang sendiri", async () => {
  gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", steps: [{ id: "composer", label: "composer install" }], git: null };
  gets["/api/sites/toko/hook"] = { configured: false };
  render(<Deploy name="toko" />);
  const go = await screen.findByRole("button", { name: t("ops.dp.run", { n: 1 }) }).catch(async () => {
    fireEvent.click(screen.getAllByRole("checkbox")[0]);
    return screen.findByRole("button", { name: t("ops.dp.run", { n: 1 }) });
  });
  fireEvent.click(go);
  await gone();
});

it("Basic auth: galat menambah pengguna hilang sendiri", async () => {
  gets["/api/sites/toko/auth"] = { users: [] };
  render(<AuthUsers name="toko" enabled />);
  fireEvent.change(await screen.findByLabelText(t("login.user")), { target: { value: "penguji" } });
  const form = document.querySelector("form")!;
  fireEvent.change(form.querySelector('input[type="password"]')!, { target: { value: "contoh-uji-123" } });
  fireEvent.submit(form);
  await gone();
});
