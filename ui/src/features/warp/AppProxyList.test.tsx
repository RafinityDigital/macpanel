// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import AppProxyList, { APP_PROXY_PAGE } from "./AppProxyList";
import type { AppProxy } from "./model";

const app = (id: string): AppProxy => ({ id, name: id, state: "running", supported: true, available: true, reason: "", uses_warp: false, other: false, value: "", login: false, reachable: null, kind: "compose", services: ["web"] });
const many = (n: number) => Array.from({ length: n }, (_, i) => app(`proyek-${String(i + 1).padStart(2, "0")}`));
const row = (a: AppProxy) => <li key={a.id}>{a.name}</li>;

afterEach(() => { cleanup(); setLang("id"); });

describe("daftar proxy aplikasi Docker", () => {
  it("Docker mati: menyebut sebabnya, bukan 'belum ada aplikasi'", () => {
    render(<AppProxyList apps={[]} docker={false} row={row} />);
    expect(screen.getByText(/Docker belum berjalan/)).toBeTruthy();
    expect(screen.queryByText(/Belum ada aplikasi Docker/)).toBeNull();
  });

  it("Docker jalan tanpa aplikasi (atau server lama tanpa field docker): keadaan kosong biasa", () => {
    const { rerender } = render(<AppProxyList apps={[]} docker row={row} />);
    expect(screen.getByText(/Belum ada aplikasi Docker/)).toBeTruthy();
    rerender(<AppProxyList apps={[]} row={row} />);
    expect(screen.getByText(/Belum ada aplikasi Docker/)).toBeTruthy();
  });

  it("sedikit aplikasi: semua tampil, tanpa kotak cari dan tanpa tombol halaman", () => {
    render(<AppProxyList apps={many(APP_PROXY_PAGE)} docker row={row} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(APP_PROXY_PAGE);
    expect(screen.queryByRole("searchbox")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("banyak aplikasi: dibagi per halaman dan bisa dicari", () => {
    render(<AppProxyList apps={many(12)} docker row={row} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(APP_PROXY_PAGE);
    expect(screen.queryByText("proyek-06")).toBeNull();
    const box = (screen.queryByRole("searchbox") ?? screen.getByRole("textbox")) as HTMLInputElement;
    fireEvent.change(box, { target: { value: "proyek-12" } });
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual(["proyek-12"]);
    fireEvent.change(box, { target: { value: "tidak-ada-xyz" } });
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getByText(/Tidak ada yang cocok dengan “tidak-ada-xyz”/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hapus pencarian" }));
    expect(box.value).toBe("");
    expect(screen.getAllByRole("listitem")).toHaveLength(APP_PROXY_PAGE);
  });

  it("UI Inggris tidak memuat teks Indonesia", () => {
    setLang("en");
    render(<AppProxyList apps={[]} docker={false} row={row} />);
    expect(screen.getByText(/Docker is not running/)).toBeTruthy();
  });
});
