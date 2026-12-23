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

describe("gaya dan aksen perangkat", () => {
  it("bawaan Studio bila belum memilih atau nilai rusak", () => {
    expect(S.currentSkin()).toBe("studio");
    expect(S.hasDeviceSkin()).toBe(false);
    localStorage.setItem("panel-skin", "<script>");
    expect(S.currentSkin()).toBe("studio");
  });
  it("pilihan tersimpan selalu menang atas gaya bawaan, termasuk bawaan lama; null kembali ke Studio", () => {
    for (const { id } of SKINS) {
      localStorage.setItem("panel-skin", id);
      S.applyAppearance();
      expect(el.getAttribute("data-skin")).toBe(id);
    }
    S.setSkin(null);
    expect(localStorage.getItem("panel-skin")).toBeNull();
    expect(el.getAttribute("data-skin")).toBe("studio");
  });
  it("theme-color mengikuti latar gaya dan mode", () => {
    document.head.insertAdjacentHTML("beforeend", '<meta name="theme-color" content="">');
    const color = () => document.querySelector('meta[name="theme-color"]')!.getAttribute("content");
    S.setSkin("laut");
    expect(color()).toBe("#f1efe8");
    S.setDevicePref("dark");
    expect(color()).toBe("#0a111c");
    S.setSkin(null);
    expect(color()).toBe("#1a1a19");
  });
  it("setSkin menyimpan dan memasang data-skin", () => {
    S.setSkin("bengkel");
    expect(localStorage.getItem("panel-skin")).toBe("bengkel");
    expect(el.getAttribute("data-skin")).toBe("bengkel");
    S.setSkin("mesin");
    expect(el.getAttribute("data-skin")).toBe("mesin");
  });
  it("aksen: hanya #rrggbb, huruf kecil; rusak diabaikan; null mengembalikan bawaan gaya", () => {
    S.setAccent("#C2410C");
    expect(S.currentAccent()).toBe("#c2410c");
    S.setAccent("merah");
    expect(S.currentAccent()).toBe("#c2410c"); // masukan rusak tidak menimpa
    localStorage.setItem("panel-accent", "javascript:alert(1)");
    expect(S.currentAccent()).toBeNull();
    S.setAccent(null);
    expect(el.style.getPropertyValue("--accent")).toBe("");
  });
  it("aksen memasang variabel aman kontras dan menghitung ulang saat mode berubah", () => {
    S.setSkin("bengkel");
    S.setAccent("#c6f432");
    expect(el.style.getPropertyValue("--accent")).toBe("#c6f432");
    const lightPrimary = el.style.getPropertyValue("--primary");
    expect(lightPrimary).not.toBe("#c6f432"); // limau tidak terbaca sebagai teks di latar terang
    S.setDevicePref("dark");
    expect(el.getAttribute("data-theme")).toBe("dark");
    expect(el.style.getPropertyValue("--primary")).not.toBe(lightPrimary);
  });
  it("memilih warna bawaan menghapus semua variabel inline", () => {
    S.setAccent("#1d4ed8");
    expect(el.style.getPropertyValue("--primary")).not.toBe("");
    S.setAccent(null);
    for (const v of ["--accent", "--on-accent", "--hover-mix", "--primary", "--on-tint", "--focus", "--tint"]) expect(el.style.getPropertyValue(v)).toBe("");
  });
});
