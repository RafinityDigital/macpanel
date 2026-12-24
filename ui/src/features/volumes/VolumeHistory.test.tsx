// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import VolumeHistory from "./VolumeHistory";
import { smartKey, usageDelta, type VolHistory, type Volume } from "./model";

const GB = 1e9;
const hist = (name: string, over: Partial<VolHistory> = {}): VolHistory => ({ mount: `/Volumes/${name}`, name, kind: "external", points: [], last_t: 0, total: 500 * GB, used: 75 * GB, mounted: true, ...over });
const live = (name: string, over: Partial<Volume> = {}): Volume => ({ name, mount: `/Volumes/${name}`, device: "/dev/disk9s1", fs: "exfat", kind: "external", bus: "USB", ssd: null, removable: true, readonly: false, total: 500 * GB, free: 425 * GB, used: 75 * GB, ...over });

afterEach(() => { cleanup(); setLang("id"); });

describe("usageDelta dan smartKey", () => {
  it("selisih akhir dikurangi awal, satu desimal; kurang dari 2 titik = null", () => {
    expect(usageDelta([[1, 10], [2, 12.34]])).toBe(2.3);
    expect(usageDelta([[1, 30], [2, 40], [3, 25]])).toBe(-5);
    expect(usageDelta([[1, 30], [2, 30]])).toBe(0);
    expect(usageDelta([[1, 30]])).toBeNull();
    expect(usageDelta([])).toBeNull();
  });
  it("status SMART dipetakan dari daftar tertutup", () => {
    expect(smartKey("Verified")).toBe("vol.smart.ok");
    expect(smartKey("Failing")).toBe("vol.smart.bad");
    expect(smartKey("Not Supported")).toBe("vol.smart.none");
    for (const v of ["", "Aneh", null, undefined]) expect(smartKey(v)).toBe("vol.smart.unknown");
  });
});

describe("riwayat disk tambahan di Pantau", () => {
  it("tanpa disk: tidak menggambar apa pun", () => {
    const { container } = render(<VolumeHistory vols={[]} volumes={[]} label="1 jam" />);
    expect(container.innerHTML).toBe("");
  });

  it("disk baru dicolok tanpa sampel: tampil dengan pemakaian sekarang dan penjelasan bahwa riwayat menyusul", () => {
    render(<VolumeHistory vols={[hist("SSD - Ext")]} volumes={[live("SSD - Ext", { smart: "Not Supported" })]} label="1 jam" />);
    expect(screen.getByText("SSD - Ext")).toBeTruthy();
    expect(screen.getByText(/15% terpakai, 425 GB bebas dari 500 GB/)).toBeTruthy();
    expect(screen.getByText(/arah perubahan muncul setelah 2 titik/)).toBeTruthy();
    expect(screen.getByText(/Kesehatan dan suhu tidak dilaporkan disk ini/)).toBeTruthy();
    expect(screen.queryByText("Tidak tersambung")).toBeNull();
  });

  it("naik, turun, dan tetap ditulis dengan angka berkoma", () => {
    render(
      <VolumeHistory
        vols={[hist("naik", { points: [[1, 10], [2, 12.5]] }), hist("turun", { points: [[1, 40], [2, 38]] }), hist("tetap", { points: [[1, 5], [2, 5]] })]}
        volumes={[live("naik", { smart: "Verified" }), live("turun", { smart: "Failing" }), live("tetap")]}
        label="24 jam"
      />,
    );
    expect(screen.getByText(/Naik 2,5 poin persen/)).toBeTruthy();
    expect(screen.getByText(/Turun 2 poin persen/)).toBeTruthy();
    expect(screen.getByText(/Tidak berubah dalam rentang ini/)).toBeTruthy();
    expect(screen.getByText(/Kesehatan \(SMART\): sehat/)).toBeTruthy();
    expect(screen.getByText(/disk melaporkan kerusakan/)).toBeTruthy();
    expect(screen.getByText(/Kesehatan disk tidak diketahui/)).toBeTruthy();
    expect(screen.getByText(/24 jam/)).toBeTruthy();
  });

  it("disk yang dicabut tetap terlihat, ditandai, dengan waktu terakhir terlihat dan tanpa klaim kesehatan", () => {
    const { container } = render(<VolumeHistory vols={[hist("HDD - RA", { mounted: false, last_t: 1_800_000_000, used: 490 * GB, points: [[1, 98], [2, 98]] })]} volumes={[]} label="7 hari" />);
    expect(screen.getByText("Tidak tersambung")).toBeTruthy();
    expect(screen.getByText(/Terakhir terlihat/)).toBeTruthy();
    expect(screen.queryByText(/Kesehatan/)).toBeNull();
    expect(screen.queryByText("Penuh")).toBeNull();
    expect(container.querySelector(".vol-off")).toBeTruthy();
  });

  it("hampir penuh dan penuh diberi tanda saat terpasang", () => {
    render(<VolumeHistory vols={[hist("a", { used: 460 * GB }), hist("b", { used: 490 * GB })]} volumes={[live("a"), live("b")]} label="1 jam" />);
    expect(screen.getByText("Hampir penuh")).toBeTruthy();
    expect(screen.getByText("Penuh")).toBeTruthy();
  });

  it("server lama tanpa field vols: tetap menampilkan disk non-internal yang terpasang", () => {
    render(<VolumeHistory vols={undefined} volumes={[live("usb"), live("Macintosh HD", { kind: "internal", mount: "/System/Volumes/Data" })]} label="1 jam" />);
    expect(screen.getByText("usb")).toBeTruthy();
    expect(screen.queryByText("Macintosh HD")).toBeNull();
  });

  it("bahasa Inggris tidak menyisakan teks Indonesia", () => {
    setLang("en");
    render(<VolumeHistory vols={[hist("x", { points: [[1, 10], [2, 13]] }), hist("y", { mounted: false, last_t: 1_800_000_000 })]} volumes={[live("x", { smart: "Not Supported" })]} label="1 hour" />);
    expect(screen.getByText(/Up 3 percentage points/)).toBeTruthy();
    expect(screen.getByText("Not connected")).toBeTruthy();
    expect(screen.getByText(/does not report health or temperature/)).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/terpakai|Terakhir|Kesehatan|poin persen/);
  });
});
