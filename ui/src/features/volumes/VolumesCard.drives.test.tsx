// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import type { Drive, DriveCheck } from "./drives";
import { procNames, unmountedVols, driveVolAt } from "./drives";
import type { Volume } from "./model";

const GB = 1e9;
const posts: { url: string; body: unknown }[] = [];
const gets: string[] = [];
let check: DriveCheck = { ok: true, block: [], busy: [], warn: [], force_ok: true };
const vol = (over: Partial<Volume>): Volume => ({ name: "x", mount: "/x", device: "/dev/disk9", fs: "apfs", kind: "external", bus: "USB", ssd: null, removable: true, readonly: false, total: 240 * GB, free: 140 * GB, used: 100 * GB, ...over });
const volumes: Volume[] = [vol({ name: "Macintosh HD", mount: "/System/Volumes/Data", kind: "internal", removable: false }), vol({ name: "SSD - Ext", mount: "/Volumes/SSD - Ext" })];
// APFS SSD: physical disk disk4, volume in container disk5. ExFAT HDD plugged in but not mounted.
const disks: Drive[] = [
  { id: "disk4", name: "SA400", size: 240 * GB, bus: "USB", ejectable: true, volumes: [{ id: "disk5s1", disk: "disk4", name: "SSD - Ext", size: 240 * GB, fs: "APFS", fs_type: "apfs", mounted: true, mount: "/Volumes/SSD - Ext", locked: false, mountable: true }] },
  { id: "disk6", name: "HDD", size: 500 * GB, bus: "USB", ejectable: true, volumes: [{ id: "disk6s1", disk: "disk6", name: "HDD - RA", size: 500 * GB, fs: "ExFAT", fs_type: "exfat", mounted: false, mount: "", locked: false, mountable: true }] },
];
const images: Drive[] = [
  { id: "disk20", name: "Pemasang", size: GB, bus: "Disk Image", ejectable: true, image: true, volumes: [{ id: "disk21s1", disk: "disk20", name: "Pemasang", size: GB, fs: "APFS", fs_type: "apfs", mounted: true, mount: "/Volumes/Pemasang", locked: false, mountable: true }] },
];

vi.mock("../../api", () => ({
  get: async (u: string) => {
    gets.push(u);
    if (u === "/api/sys/drives") return { disks, images };
    if (u.startsWith("/api/sys/drive/check")) return check;
    return {};
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    return { job: 7 };
  },
  errText: (e: unknown) => (e instanceof Error ? e.message : String(e)),
}));
vi.mock("../../jobs", () => ({ trackJob: () => {} }));

import VolumesCard from "./VolumesCard";

const q = { data: { volumes }, loading: false, error: "", reload: () => {} };
const btn = (name: RegExp) => screen.getByRole("button", { name });

beforeEach(() => {
  posts.length = 0;
  gets.length = 0;
  check = { ok: true, block: [], busy: [], warn: [], force_ok: true };
});
afterEach(() => {
  cleanup();
  setLang("id");
});

describe("external disk model", () => {
  it("unmounted volumes and lookup by mount point", () => {
    expect(unmountedVols(disks).map((x) => x.vol.id)).toEqual(["disk6s1"]);
    expect(driveVolAt(disks, "/Volumes/SSD - Ext")?.drive.id).toBe("disk4");
    expect(driveVolAt(disks, "/System/Volumes/Data")).toBeNull();
    expect(procNames([{ pid: 1, name: "a" }, { pid: 2, name: "a" }, { pid: 3, name: "b" }, { pid: 4, name: "c" }], 2)).toEqual({ names: ["a", "b"], more: 1 });
  });
});

describe("Mounted disks card: mount and unmount", () => {
  it("no external disk: says so plainly, with a Check again button that reads again", async () => {
    const saved = disks.splice(0);
    try {
      const reload = vi.fn();
      render(<VolumesCard q={{ ...q, data: { volumes: volumes.slice(0, 1) }, reload }} onOpen={() => {}} />);
      await screen.findByText("Tidak ada disk eksternal yang terbaca");
      const before = gets.length;
      fireEvent.click(btn(/Periksa lagi/));
      expect(reload).toHaveBeenCalled();
      await waitFor(() => expect(gets.length).toBeGreaterThan(before));
    } finally {
      disks.push(...saved);
    }
  });

  it("with an external disk: no message about a missing disk", async () => {
    render(<VolumesCard q={q} onOpen={() => {}} />);
    await screen.findByRole("region", { name: "Tercolok, belum terpasang" });
    expect(screen.queryByText("Tidak ada disk eksternal yang terbaca")).toBeNull();
  });

  it("a plugged-in disk that is not mounted shows its name, size, format and the status Tidak terpasang; Pasang sends the volume id", async () => {
    render(<VolumesCard q={q} onOpen={() => {}} />);
    const sec = await screen.findByRole("region", { name: "Tercolok, belum terpasang" });
    expect(within(sec).getByText("HDD - RA")).toBeTruthy();
    expect(within(sec).getByText("Tidak terpasang")).toBeTruthy();
    expect(within(sec).getByText(/500 GB · ExFAT · di disk HDD/)).toBeTruthy();
    const mount = btn(/Pasang HDD - RA/) as HTMLButtonElement;
    fireEvent.click(mount);
    expect(mount.disabled).toBe(false); // the focus must not be lost while processing
    expect(mount.getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(mount);
    await waitFor(() => expect(posts).toEqual([{ url: "/api/sys/drive", body: { action: "mount", id: "disk6s1" } }]));
  });

  it("an internal disk has no Lepas button; an external disk has one", async () => {
    render(<VolumesCard q={q} onOpen={() => {}} />);
    await screen.findByRole("button", { name: /Lepas SSD - Ext/ });
    expect(screen.queryByRole("button", { name: /Lepas Macintosh HD/ })).toBeNull();
  });

  it("the Lepas dialog explains the difference between unmount and eject, checks again when the choice changes, then sends the volume id", async () => {
    render(<VolumesCard q={q} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Lepas SSD - Ext/ }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/disk tetap tercolok/)).toBeTruthy();
    expect(within(dlg).getByText(/baru muncul lagi setelah dicolok ulang/)).toBeTruthy();
    await within(dlg).findByText("Tidak ada yang sedang memakai disk ini.");
    expect(gets).toContain("/api/sys/drive/check?id=disk5s1");
    fireEvent.click(within(dlg).getByRole("radio", { name: /Keluarkan/ }));
    await waitFor(() => expect(gets).toContain("/api/sys/drive/check?id=disk5s1&eject=1"));
    const go = await waitFor(() => {
      const b = within(dlg).getAllByRole("button").find((x) => x.textContent === "Keluarkan") as HTMLButtonElement;
      expect(b.disabled).toBe(false);
      return b;
    });
    fireEvent.click(go);
    await waitFor(() => expect(posts).toEqual([{ url: "/api/sys/drive", body: { action: "eject", id: "disk5s1", force: false, confirm: "" } }]));
  });

  it("disk image: Keluarkan without the unmount only choice, and it says that the file is not deleted", async () => {
    render(<VolumesCard q={{ ...q, data: { volumes: [...volumes, vol({ name: "Pemasang", mount: "/Volumes/Pemasang", kind: "image", readonly: true })] } }} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "Keluarkan Pemasang" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).queryAllByRole("radio")).toEqual([]);
    expect(within(dlg).getByText(/tidak dihapus/)).toBeTruthy();
    await within(dlg).findByText("Tidak ada yang sedang memakai disk ini.");
    fireEvent.click(within(dlg).getByRole("button", { name: "Keluarkan" }));
    await waitFor(() => expect(posts).toEqual([{ url: "/api/sys/drive", body: { action: "eject", id: "disk21s1", force: false, confirm: "" } }]));
  });

  it("a running Docker blocks without an option to force", async () => {
    check = { ok: false, block: ["Docker (Colima) sedang berjalan dan menyimpan datanya di 'SSD - Ext'."], busy: [{ pid: 9, name: "limactl" }], warn: [], force_ok: false };
    render(<VolumesCard q={q} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Lepas SSD - Ext/ }));
    const dlg = await screen.findByRole("dialog");
    await within(dlg).findByText(/Docker \(Colima\) sedang berjalan/);
    expect(within(dlg).queryByRole("checkbox")).toBeNull();
    const go = within(dlg).getAllByRole("button").find((x) => x.textContent === "Lepas saja") as HTMLButtonElement;
    expect(go.disabled).toBe(true);
  });

  it("English: the block reason and the note from lab show translated", async () => {
    setLang("en");
    check = {
      ok: false,
      block: ["Docker (Colima) sedang berjalan dan menyimpan datanya di 'SSD - Ext'. Matikan Docker dulu di halaman Docker, lalu lepas disk ini. Melepasnya sekarang bisa merusak image, container, dan volume"],
      busy: [],
      warn: ["'SSD - Ext' adalah tujuan backup. Backup berikutnya menunggu disk ini dipasang lagi"],
      force_ok: false,
    };
    render(<VolumesCard q={q} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Unmount SSD - Ext/ }));
    const dlg = await screen.findByRole("dialog");
    await within(dlg).findByText(/^Docker \(Colima\) is running and keeps its data on 'SSD - Ext'\. Stop Docker/);
    within(dlg).getByText("'SSD - Ext' is a backup destination. The next backup waits until this disk is mounted again");
    expect(dlg.textContent).not.toMatch(/sedang berjalan|tujuan backup/);
  });

  it("English: the word typed is 'force', what is sent is still 'paksa' (required by the server)", async () => {
    setLang("en");
    check = { ok: false, block: [], busy: [{ pid: 1, name: "Preview" }], warn: [], force_ok: true };
    render(<VolumesCard q={q} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Unmount SSD - Ext/ }));
    const dlg = await screen.findByRole("dialog");
    fireEvent.click(await within(dlg).findByRole("checkbox"));
    expect(dlg.textContent).not.toMatch(/paksa/);
    fireEvent.change(within(dlg).getByLabelText("Type force to continue"), { target: { value: "force" } });
    const go = within(dlg).getAllByRole("button").find((x) => x.className.includes("btn-danger")) as HTMLButtonElement;
    expect(go.disabled).toBe(false);
    fireEvent.click(go);
    await waitFor(() => expect(posts[0].body).toMatchObject({ force: true, confirm: "paksa" }));
  });

  it("open files: the list of processes shows, forcing needs a checkmark and typing paksa", async () => {
    check = { ok: false, block: [], busy: [{ pid: 1, name: "Preview" }, { pid: 2, name: "Terminal" }], warn: [], force_ok: true };
    render(<VolumesCard q={q} onOpen={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: /Lepas SSD - Ext/ }));
    const dlg = await screen.findByRole("dialog");
    await within(dlg).findByText(/Preview, Terminal/);
    const go = () => within(dlg).getAllByRole("button").find((x) => x.textContent === "Lepas saja") as HTMLButtonElement;
    expect(go().disabled).toBe(true);
    fireEvent.click(within(dlg).getByRole("checkbox"));
    expect(go().disabled).toBe(true);
    fireEvent.change(within(dlg).getByPlaceholderText("paksa"), { target: { value: "paksa" } });
    expect(go().disabled).toBe(false);
    fireEvent.click(go());
    await waitFor(() => expect(posts).toEqual([{ url: "/api/sys/drive", body: { action: "unmount", id: "disk5s1", force: true, confirm: "paksa" } }]));
  });
});
