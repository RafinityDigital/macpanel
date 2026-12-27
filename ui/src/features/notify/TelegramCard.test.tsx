// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../../i18n";

const empty = { enabled: false, token_set: false, bot: "", chat: "", chat_name: "", last: { at: 0, ok: false } };
const TOKEN = `123456789:${"A".repeat(35)}`;
let tg: Record<string, unknown> | undefined;
let chats: object[];
const posts: [string, unknown][] = [];
vi.mock("../../api", () => ({
  get: async () => ({ telegram: tg }),
  post: async (path: string, body: Record<string, unknown>) => {
    posts.push([path, body]);
    if (path.endsWith("/chats")) return { chats };
    if (path.endsWith("/test")) return { ok: false, error: "bot tidak boleh menulis ke chat ini; tekan Start di bot atau masukkan lagi ke grupnya" };
    if (body.token) tg = { ...tg, token_set: true, bot: "toko_bot" };
    else tg = { ...tg, ...body };
    return tg;
  },
  errText: String,
}));
import TelegramCard from "./TelegramCard";

beforeEach(() => { setLang("id"); tg = { ...empty }; chats = []; posts.length = 0; });
afterEach(() => { cleanup(); setLang("id"); });
const btn = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });

it("leads from the token to the chat, and only then offers to turn it on", async () => {
  render(<TelegramCard />);
  const field = await screen.findByLabelText<HTMLInputElement>("Token bot (rahasia)");
  expect(field.type).toBe("password");
  expect(screen.queryByRole("button", { name: "Cari chat" })).toBeNull();
  fireEvent.change(field, { target: { value: "salah" } });
  expect(btn("Simpan token").disabled).toBe(true);
  fireEvent.change(field, { target: { value: ` ${TOKEN} ` } });
  fireEvent.click(btn("Simpan token"));
  await screen.findByRole("button", { name: "Cari chat" });
  expect(posts).toEqual([["/api/notify/telegram", { token: TOKEN }]]);
  await waitFor(() => expect(field.value).toBe(""));
  expect(screen.queryByRole("button", { name: "Aktifkan" })).toBeNull();
  fireEvent.click(btn("Cari chat"));
  expect(await screen.findByText(/Belum ada chat/)).toBeTruthy();
  await waitFor(() => expect(btn("Cari chat").disabled).toBe(false));
  chats = [{ id: "-1001", name: "Tim Dev", type: "supergroup" }];
  fireEvent.click(btn("Cari chat"));
  await waitFor(() => expect(btn(/^Kirim ke sini/).disabled).toBe(false));
  fireEvent.click(btn(/^Kirim ke sini/));
  await screen.findByRole("button", { name: "Aktifkan" });
  expect(posts.at(-1)).toEqual(["/api/notify/telegram", { chat: "-1001", chat_name: "Tim Dev" }]);
});

it("a failed test says why, in English too", async () => {
  setLang("en");
  tg = { ...empty, token_set: true, bot: "toko_bot", chat: "77", chat_name: "Ani" };
  render(<TelegramCard />);
  fireEvent.click(await screen.findByRole("button", { name: "Send test message" }));
  expect(await screen.findByText(/the bot may not write to this chat/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/settings\.|bot tidak|Dikirim/);
});

it("an old server without Telegram shows no card", async () => {
  tg = undefined;
  const { container } = render(<TelegramCard />);
  await waitFor(() => expect(container.innerHTML).toBe(""));
});
