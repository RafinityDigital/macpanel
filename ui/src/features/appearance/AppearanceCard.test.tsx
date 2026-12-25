// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import AppearanceCard from "./AppearanceCard";
import { setLang } from "../../i18n";
import { setAccent } from "../../settings";
import { ACCENTS } from "../../skins";

beforeEach(() => {
  setLang("en");
  setAccent(null);
});
afterEach(() => {
  cleanup();
  setAccent(null);
});

const field = () => screen.getByLabelText("Pick your own accent color");
const dot = () => field().closest("label")!;

it("the free color shows a dropper, not a color, until it is used", () => {
  render(<AppearanceCard />);
  expect(dot().querySelector("svg")).toBeTruthy();
  expect(dot().style.background).toBe("");
  expect(dot().classList.contains("on")).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: ACCENTS[0].label }));
  expect(dot().querySelector("svg")).toBeTruthy(); // one of the ready-made colors is not a color of your own
});

it("a color of your own fills the dot and marks it as the choice", () => {
  render(<AppearanceCard />);
  fireEvent.change(field(), { target: { value: "#123456" } });
  expect(dot().querySelector("svg")).toBeNull();
  expect(dot().style.background).toBe("rgb(18, 52, 86)");
  expect(dot().classList.contains("on")).toBe(true);
  expect(screen.getByText(/#123456/)).toBeTruthy();
});
