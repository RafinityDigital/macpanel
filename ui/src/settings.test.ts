// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
vi.stubGlobal("fetch", () => Promise.resolve({ ok: false }));

const S = await import("./settings");
const { SKINS } = await import("./skins");
const el = document.documentElement;

beforeEach(() => {
  localStorage.clear();
  S.setAccent(null);
  S.setDevicePref("light");
});

describe("style and accent of the device", () => {
  it("Studio is the default when nothing is chosen or the value is broken", () => {
    expect(S.currentSkin()).toBe("studio");
    expect(S.hasDeviceSkin()).toBe(false);
    localStorage.setItem("panel-skin", "<script>");
    expect(S.currentSkin()).toBe("studio");
  });
  it("a stored choice always wins over the default style, including the old default; null goes back to Studio", () => {
    for (const { id } of SKINS) {
      localStorage.setItem("panel-skin", id);
      S.applyAppearance();
      expect(el.getAttribute("data-skin")).toBe(id);
    }
    S.setSkin(null);
    expect(localStorage.getItem("panel-skin")).toBeNull();
    expect(el.getAttribute("data-skin")).toBe("studio");
  });
  it("theme-color follows the background of the style and the mode", () => {
    document.head.insertAdjacentHTML("beforeend", '<meta name="theme-color" content="">');
    const color = () => document.querySelector('meta[name="theme-color"]')!.getAttribute("content");
    S.setSkin("laut");
    expect(color()).toBe("#f1efe8");
    S.setDevicePref("dark");
    expect(color()).toBe("#0a111c");
    S.setSkin(null);
    expect(color()).toBe("#1a1a19");
  });
  it("setSkin stores the choice and sets data-skin", () => {
    S.setSkin("konsol");
    expect(localStorage.getItem("panel-skin")).toBe("konsol");
    expect(el.getAttribute("data-skin")).toBe("konsol");
    S.setSkin("terakota");
    expect(el.getAttribute("data-skin")).toBe("terakota");
  });
  it("a device that still has a style that was removed gets Studio", () => {
    for (const gone of ["kertas", "bengkel", "mesin", "kaca"]) {
      localStorage.setItem("panel-skin", gone);
      S.applyAppearance();
      expect(el.getAttribute("data-skin")).toBe("studio");
      expect(S.hasDeviceSkin()).toBe(false);
    }
  });
  it("accent: only #rrggbb, lower case; broken values are ignored; null brings back the default of the style", () => {
    S.setAccent("#C2410C");
    expect(S.currentAccent()).toBe("#c2410c");
    S.setAccent("merah");
    expect(S.currentAccent()).toBe("#c2410c"); // broken input does not overwrite it
    localStorage.setItem("panel-accent", "javascript:alert(1)");
    expect(S.currentAccent()).toBeNull();
    S.setAccent(null);
    expect(el.style.getPropertyValue("--accent")).toBe("");
  });
  it("an accent sets variables with safe contrast and recalculates them when the mode changes", () => {
    S.setSkin("konsol");
    S.setAccent("#c6f432");
    expect(el.style.getPropertyValue("--accent")).toBe("#c6f432");
    const lightPrimary = el.style.getPropertyValue("--primary");
    expect(lightPrimary).not.toBe("#c6f432"); // lime is not readable as text on a light background
    S.setDevicePref("dark");
    expect(el.getAttribute("data-theme")).toBe("dark");
    expect(el.style.getPropertyValue("--primary")).not.toBe(lightPrimary);
  });
  it("choosing the default color removes all inline variables", () => {
    S.setAccent("#1d4ed8");
    expect(el.style.getPropertyValue("--primary")).not.toBe("");
    S.setAccent(null);
    for (const v of ["--accent", "--on-accent", "--hover-mix", "--primary", "--on-tint", "--focus", "--tint"]) expect(el.style.getPropertyValue(v)).toBe("");
  });
});
