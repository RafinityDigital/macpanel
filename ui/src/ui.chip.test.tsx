// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Chip } from "./ui";

afterEach(cleanup);
const short = (x: React.ReactNode) => render(<Chip>{x}</Chip>).container.querySelector(".chip")!.classList.contains("chip-short");

it("a short chip stays on one line on a touch screen; a long one may wrap", () => {
  expect(short("Belum terpasang")).toBe(true);
  expect(short(<>{"Gagal"}</>)).toBe(false); // only plain text can be counted
  expect(short(["Gagal (kode ", 1, ")"])).toBe(true);
  expect(short("Belum diverifikasi (https://github.com/contoh/app)")).toBe(false);
  const css = readFileSync("src/styles.css", "utf8");
  // It has to win from both places where chips may wrap, so it needs two classes and comes after them.
  const at = css.indexOf(".chip.chip-short { white-space: nowrap; }");
  expect(at).toBeGreaterThan(css.lastIndexOf(".chip { white-space: normal;"));
});
