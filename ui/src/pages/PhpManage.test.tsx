// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { setLang } from "../i18n";

const posts: [string, unknown][] = [];
let done: ((j: { status: string; output: string }) => void) | null = null;
const ini = (key: string, value: string, def: string, group = "php") => ({ key, value, default: def, hint: "", group });
vi.mock("../api", () => ({
  get: async (u: string) => {
    if (u.endsWith("/ext")) return { builtin: ["curl"], managed: [{ name: "redis", label: "Redis", installed: true, enabled: true, loaded: true, zend: false }, { name: "imagick", label: "ImageMagick", installed: false, enabled: false, loaded: false, zend: false }] };
    if (u.endsWith("/ini")) return { keys: [ini("memory_limit", "512M", "128M"), ini("max_execution_time", "", "0"), ini("pm.max_children", "10", "", "fpm")] };
    return {};
  },
  post: async (u: string, b: unknown) => { posts.push([u, b]); return { job: 1 }; },
  errText: (e: unknown) => String(e),
  fmtTime: String,
}));
vi.mock("../jobs", async (orig) => ({ ...(await orig<typeof import("../jobs")>()), trackJob: (_: number, __: string, cb: typeof done) => { done = cb; } }));

import PhpManage, { iniNow } from "./PhpManage";

beforeEach(() => { setLang("id"); posts.length = 0; done = null; });
afterEach(() => { cleanup(); setLang("id"); });

describe("Kelola PHP", () => {
  it("nilai yang sudah diubah tetap menyebut default-nya, supaya bisa dikembalikan", () => {
    expect(iniNow(ini("memory_limit", "512M", "128M"))).toBe("512M (default 128M)");
    expect(iniNow(ini("memory_limit", "128M", "128M"))).toBe("128M");
    expect(iniNow(ini("upload_max_filesize", "", "2M"))).toBe("default (2M)");
    expect(iniNow(ini("pm.max_children", "10", ""))).toBe("10");
  });

  it("max_execution_time: default yang ditulis milik FPM (30), bukan 0 dari PHP CLI yang berarti tanpa batas", () => {
    expect(iniNow(ini("max_execution_time", "", "0"))).toBe("default (30)");
    expect(iniNow(ini("max_execution_time", "120", "0"))).toBe("120 (default 30)");
    expect(iniNow(ini("max_execution_time", "0", "30"))).toBe("0 (default 30)"); // CLI sudah benar: 0 pilihan pengguna tetap 0
  });

  it("pengaturan: hanya kolom yang diisi yang dikirim, dan mengetik default mengembalikannya", async () => {
    render(<PhpManage version="8.4" onClose={() => {}} />);
    fireEvent.click(screen.getByRole("tab", { name: "Pengaturan" }));
    const mem = await screen.findByLabelText("memory_limit");
    fireEvent.change(mem, { target: { value: " 128M " } });
    fireEvent.change(screen.getByLabelText("pm.max_children"), { target: { value: "10" } }); // sama dengan sekarang: tidak ada yang berubah
    fireEvent.click(screen.getByRole("button", { name: "Simpan dan mulai ulang FPM (1)" }));
    await waitFor(() => expect(posts).toEqual([["/api/php/8.4/ini", { values: { memory_limit: "128M" } }]]));
  });

  it("ekstensi: hidup/mati dan pasang memakai rute yang benar; kegagalan kompilasi diringkas satu kalimat", async () => {
    render(<PhpManage version="8.4" onClose={() => {}} />);
    fireEvent.click(await screen.findByRole("switch", { name: "Matikan redis" }));
    await waitFor(() => expect(posts).toEqual([["/api/php/8.4/ext/redis/disable", {}]]));
    fireEvent.click(screen.getByRole("button", { name: /^Pasang ?imagick$/ }));
    await waitFor(() => expect(posts.at(-1)).toEqual(["/api/php/8.4/ext/imagick/install", {}]));
    const log = Array.from({ length: 1500 }, (_, i) => `cc -I. -c berkas${i}.c -o berkas${i}.lo`).join("\n");
    act(() => done!({ status: "gagal", output: `${log}\nlab: kompilasi imagick gagal\n` }));
    expect((await screen.findByRole("alert")).textContent).toBe("Kompilasi imagick gagal. Log lengkapnya ada di Pekerjaan.");
  });
});
