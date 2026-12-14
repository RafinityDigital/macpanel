// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Package } from "lucide-react";
import { setLang } from "../../i18n";
import { State } from "../../ui";
import { EmptySearch, EmptyState, type EmptyKind } from "./EmptyState";
import { FilterTabs, ListEmpty, ListSearch, useListView } from "../list/ListTools";

afterEach(() => {
  cleanup();
  setLang("id");
});

describe("EmptyState", () => {
  const kinds: EmptyKind[] = ["ok", "start", "search", "off"];
  for (const kind of kinds) {
    it(`${kind}: ikon tersembunyi dari pembaca layar, judul berupa teks (bukan heading), kelas jenis terpasang`, () => {
      const { container } = render(<EmptyState kind={kind} title="Judul" desc="Satu kalimat." />);
      const root = container.querySelector(".es") as HTMLElement;
      expect(root.classList.contains(`es-${kind}`)).toBe(true);
      expect(root.dataset.empty).toBe(kind);
      expect(container.querySelector(".es-ic")?.getAttribute("aria-hidden")).toBe("true");
      expect(container.querySelector("h1,h2,h3,h4,h5,h6")).toBeNull();
      expect(screen.getByText("Judul").tagName).toBe("P");
      expect(screen.getByText("Satu kalimat.")).toBeTruthy();
    });
  }

  it("ok dan search diumumkan (role=status); start dan off tidak", () => {
    for (const kind of kinds) {
      const { container, unmount } = render(<EmptyState kind={kind} title="x" />);
      const role = (container.querySelector(".es") as HTMLElement).getAttribute("role");
      expect(role).toBe(kind === "ok" || kind === "search" ? "status" : null);
      unmount();
    }
  });

  it("aksi terpanggil; tombol utama hanya di jenis start kecuali diminta", () => {
    const go = vi.fn();
    render(<EmptyState kind="start" icon={Package} title="Belum ada" action={{ label: "Tambah", onClick: go }} />);
    const b = screen.getByRole("button", { name: "Tambah" });
    expect(b.className).toContain("btn-primary");
    fireEvent.click(b);
    expect(go).toHaveBeenCalledTimes(1);
    cleanup();
    render(<EmptyState kind="ok" title="Beres" action={{ label: "Periksa lagi", onClick: go }} secondary={{ label: "Lain", onClick: go }} />);
    expect(screen.getByRole("button", { name: "Periksa lagi" }).className).not.toContain("btn-primary");
    expect(document.querySelector(".es-act")?.classList.contains("row")).toBe(true);
    cleanup();
    render(<EmptyState kind="off" title="Mati" action={{ label: "Nyalakan", onClick: go, primary: true }} />);
    expect(screen.getByRole("button", { name: "Nyalakan" }).className).toContain("btn-primary");
  });

  it("aksi tanpa onClick dengan href menjadi tautan; tautan luar dibuka di tab baru dengan aman", () => {
    render(<EmptyState kind="off" title="Mati" action={{ label: "Buka", href: "#/docker" }} secondary={{ label: "Panduan", href: "https://example.com/x" }} />);
    expect(screen.getByRole("link", { name: "Buka" }).getAttribute("href")).toBe("#/docker");
    const ext = screen.getByRole("link", { name: "Panduan" });
    expect(ext.getAttribute("target")).toBe("_blank");
    expect(ext.getAttribute("rel")).toContain("noopener");
  });

  it("aksi nonaktif tidak terpanggil", () => {
    const go = vi.fn();
    render(<EmptyState kind="start" title="x" action={{ label: "Buat", onClick: go, disabled: true }} />);
    fireEvent.click(screen.getByRole("button", { name: "Buat" }));
    expect(go).not.toHaveBeenCalled();
  });

  it("varian ringkas memberi kelas es-compact", () => {
    const { container } = render(<EmptyState kind="ok" compact title="x" />);
    expect(container.querySelector(".es-compact")).toBeTruthy();
  });

  it("search: menyebut kueri dan tombol Hapus pencarian; tanpa kueri berarti saringan: Reset filter", () => {
    const clear = vi.fn();
    render(<EmptySearch q="  redis " onClear={clear} />);
    expect(screen.getByText("Tidak ada yang cocok dengan “redis”")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hapus pencarian" }));
    expect(clear).toHaveBeenCalledTimes(1);
    cleanup();
    render(<EmptySearch q="" onClear={clear} />);
    fireEvent.click(screen.getByRole("button", { name: "Reset filter" }));
    expect(clear).toHaveBeenCalledTimes(2);
  });

  it("bahasa Inggris memakai teks Inggris", () => {
    setLang("en");
    render(<EmptySearch q="abc" onClear={() => {}} />);
    expect(screen.getByText("Nothing matches “abc”")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Clear search" })).toBeTruthy();
  });
});

describe("State dengan keadaan kosong", () => {
  it("emptyState kaya dirender lengkap dengan aksinya", () => {
    const go = vi.fn();
    render(
      <State loading={false} error="" empty emptyState={{ kind: "ok", title: "Semua sudah terbaru", desc: "Diperiksa tadi.", action: { label: "Periksa lagi", onClick: go } }}>
        isi
      </State>,
    );
    expect(screen.getByRole("status").textContent).toContain("Semua sudah terbaru");
    fireEvent.click(screen.getByRole("button", { name: "Periksa lagi" }));
    expect(go).toHaveBeenCalled();
    expect(screen.queryByText("isi")).toBeNull();
  });

  it("emptyText lama tetap didukung (kompatibel), tampil sebagai EmptyState ringkas", () => {
    const { container } = render(
      <State loading={false} error="" empty emptyText="Kosong lama">
        isi
      </State>,
    );
    expect(screen.getByText("Kosong lama")).toBeTruthy();
    expect(container.querySelector(".es.es-compact")).toBeTruthy();
  });

  it("galat dan memuat tetap didahulukan dari kosong", () => {
    render(<State loading={false} error="putus" empty emptyState={{ kind: "ok", title: "Beres" }}>x</State>);
    expect(screen.queryByText("Beres")).toBeNull();
    expect(screen.getByRole("alert")).toBeTruthy();
  });
});

const ITEMS = ["nginx", "redis", "mariadb", "php", "node", "go", "python", "pnpm", "mise"].map((n, i) => ({ n, kind: i % 2 ? "b" : "a" }));
const FACETS = [
  { id: "a", label: "A", test: (x: { kind: string }) => x.kind === "a" },
  { id: "b", label: "B", test: (x: { kind: string }) => x.kind === "b" },
];

function Harness() {
  const lv = useListView(ITEMS, (x) => x.n, 20, FACETS);
  return (
    <>
      <FilterTabs lv={lv} label="saring" />
      <ListSearch lv={lv} label="Cari" />
      {lv.filteredCount === 0 ? <ListEmpty lv={lv} /> : <ul>{lv.view.rows.map((x) => <li key={x.n}>{x.n}</li>)}</ul>}
    </>
  );
}

describe("reset pencarian benar-benar mengosongkan kueri dan saringan", () => {
  it("Hapus pencarian mengosongkan kotak cari dan memunculkan semua item lagi", () => {
    render(<Harness />);
    const box = screen.getByRole("searchbox") as HTMLInputElement;
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Hapus pencarian" }));
    expect(box.value).toBe("");
    expect(screen.getAllByRole("listitem")).toHaveLength(ITEMS.length);
  });

  it("kueri + saringan sekaligus: satu klik mengembalikan saringan ke Semua juga", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: /^B/ }));
    const box = screen.getByRole("searchbox") as HTMLInputElement;
    fireEvent.change(box, { target: { value: "nginx" } }); // nginx ada di saringan A, bukan B
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Hapus pencarian" }));
    expect(box.value).toBe("");
    expect(screen.getByRole("button", { name: /^Semua|^All/ }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getAllByRole("listitem")).toHaveLength(ITEMS.length);
  });
});
