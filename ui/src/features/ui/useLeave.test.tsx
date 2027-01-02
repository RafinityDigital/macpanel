// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import { useLeave } from "./useLeave";

let heard: string[] = []; // what the rest of the panel hears of
let free = () => {};
const listen = () => void heard.push(location.hash);

function Page({ dirty, onStay }: { dirty: boolean; onStay?: () => void }) {
  const leave = useLeave(dirty, "Peran ini belum disimpan.", onStay);
  free = leave.free;
  return <><a href="#/menu">menu</a>{leave.dialog}</>;
}
const wait = () => act(async () => { await new Promise((r) => setTimeout(r, 40)); });
const go = async (f: () => void) => { act(f); await wait(); };
const asks = () => screen.queryByRole("dialog") !== null;
const press = (name: string) => go(() => void fireEvent.click(screen.getByRole("button", { name })));

beforeEach(async () => {
  setLang("id");
  await go(() => { location.hash = "#/asal"; });
  await go(() => { location.hash = "#/formulir"; });
  heard = [];
  addEventListener("hashchange", listen);
});
afterEach(() => { cleanup(); removeEventListener("hashchange", listen); });

it.each([
  ["a link", () => void fireEvent.click(screen.getByRole("link", { name: "menu" })), "#/menu"],
  ["the search", () => { location.hash = "#/cari"; }, "#/cari"],
  ["the Back button", () => history.back(), "#/asal"],
] as [string, () => void, string][])("leaving by %s: nothing moves before the answer, and then it goes where it was going", async (_, leave, to) => {
  render(<Page dirty />);
  await go(leave);
  expect([asks(), location.hash, heard]).toEqual([true, "#/formulir", []]);
  await press("Tetap di sini");
  expect([asks(), location.hash, heard]).toEqual([false, "#/formulir", []]);
  await go(leave); // it asks again the next time
  expect(asks()).toBe(true);
  await press("Buang perubahan");
  expect([asks(), location.hash, heard]).toEqual([false, to, [to]]);
});

it("staying says so to the page, and the way back in the browser is as long as before", async () => {
  let stayed = 0;
  render(<Page dirty onStay={() => stayed++} />);
  await go(() => { location.hash = "#/cari"; });
  await press("Tetap di sini");
  expect(stayed).toBe(1);
  cleanup();
  await go(() => history.back());
  expect(location.hash).toBe("#/asal");
  await go(() => history.forward());
  expect(location.hash).toBe("#/formulir");
});

it("without changes, after saving, and once the page is gone nobody is asked", async () => {
  const { rerender, unmount } = render(<Page dirty={false} />);
  await go(() => { location.hash = "#/cari"; });
  expect([asks(), location.hash]).toEqual([false, "#/cari"]);
  rerender(<Page dirty />);
  free();
  await go(() => { location.hash = "#/disimpan"; });
  expect([asks(), location.hash]).toEqual([false, "#/disimpan"]);
  unmount();
  render(<Page dirty />).unmount();
  await go(() => history.back());
  expect([asks(), location.hash]).toEqual([false, "#/cari"]);
});
