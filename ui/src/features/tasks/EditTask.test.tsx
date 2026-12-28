// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { setLang } from "../../i18n";
import { setRole } from "../../role";
import type { TaskDef } from "./AddTask";

let def: TaskDef;
let status = "terjadwal";
const posts: [string, unknown][] = [];
let refuse = "";
vi.mock("../../api", () => ({
  get: async (u: string) => {
    if (/^\/api\/tasks\/(worker|job)$/.test(u)) return { tasks: [{ name: def.members[0].name, status, pid: "-", exit: "0", schedule: def.schedule ?? "KeepAlive", cmd: "x" }] };
    if (u.startsWith("/api/tasks/")) return structuredClone(def);
    if (u === "/api/php") return { php: [{ version: "8.3", installed: true }, { version: "8.4", installed: true }] };
    if (u === "/api/php/default") return { brew_linked: "8.5" };
    return { projects: [] };
  },
  post: async (u: string, b: unknown) => {
    if (refuse) throw new Error(refuse);
    posts.push([u, b]);
    return {};
  },
  errText: (e: unknown) => (e as Error).message,
  fmtTime: String,
}));

import Tasks from "../../pages/Tasks";
import { AsViewer } from "../../readonly.testkit";

const base: TaskDef = { name: "malam", members: [{ name: "malam", on: true }], type: "php", dir: "/w/toko", cmd: "php artisan a", script: "", url: "", php: "8.4", env: [], schedule: "30 03 * * *" };
const open = async (sub: string, name: string) => {
  render(<Tasks sub={sub} />);
  fireEvent.click(await screen.findByRole("button", { name: `Ubah ${name}` }));
  return within(await screen.findByRole("dialog"));
};
const save = (d: ReturnType<typeof within>) => fireEvent.click(d.getByRole("button", { name: "Simpan" }));

describe("editing a worker or cron job", () => {
  beforeEach(() => { setLang("id"); setRole("admin"); posts.length = 0; refuse = ""; status = "terjadwal"; def = structuredClone(base); });
  afterEach(() => { cleanup(); setRole("admin"); });

  it("the form opens with what the task has now, and only the changed field is sent", async () => {
    const d = await open("job", "malam");
    expect((d.getByLabelText("Nama") as HTMLInputElement).disabled).toBe(true);
    expect((d.getByLabelText("Tipe") as HTMLSelectElement).value).toBe("php");
    expect((d.getByLabelText("Folder kerja") as HTMLInputElement).value).toBe("/w/toko");
    expect((d.getByLabelText(/Versi PHP/) as HTMLSelectElement).value).toBe("8.4");
    expect((d.getByLabelText("Pola") as HTMLSelectElement).value).toBe("daily");
    expect((d.getByLabelText(/^Jam/) as HTMLInputElement).value).toBe("03:30");
    fireEvent.change(d.getByLabelText("Perintah"), { target: { value: "php artisan b" } });
    save(d);
    await waitFor(() => expect(posts).toEqual([["/api/tasks/job/malam/edit", { type: "php", cmd: "php artisan b" }]]));
    expect((await screen.findByText("Perubahan malam disimpan.")).closest("[role=status], [role=alert], .alert")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("nothing changed: Save closes the form without restarting anything", async () => {
    save(await open("job", "malam"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts).toEqual([]);
  });

  it("a new schedule, and the automatic PHP version", async () => {
    const d = await open("job", "malam");
    fireEvent.change(d.getByLabelText(/^Jam/), { target: { value: "04:15" } });
    fireEvent.change(d.getByLabelText(/Versi PHP/), { target: { value: "" } });
    save(d);
    await waitFor(() => expect(posts[0][1]).toEqual({ php: "auto", at: "04:15" }));
  });

  it("a process of a group: says that all of them change, and which variables stay", async () => {
    def = { ...base, name: "antre", members: [{ name: "antre-1", on: true }, { name: "antre-2", on: true }], procs: 2, env: ["PORT"], schedule: undefined };
    const d = await open("worker", "antre-1");
    expect(d.getByText("Berlaku untuk semua prosesnya: antre-1, antre-2.")).toBeTruthy();
    expect(d.getByText("Variabel lingkungannya tetap: PORT.")).toBeTruthy();
    fireEvent.change(d.getByLabelText("Jumlah proses"), { target: { value: "3" } });
    save(d);
    await waitFor(() => expect(posts).toEqual([["/api/tasks/worker/antre-1/edit", { procs: 3 }]]));
  });

  it("a schedule this form has no pattern for is shown and kept, until the user chooses a new one", async () => {
    def = { ...base, schedule: "every 90s" };
    let d = await open("job", "malam");
    expect(d.queryByLabelText("Pola")).toBeNull();
    expect(d.getByText(/Jadwal sekarang: Setiap 90 detik/)).toBeTruthy();
    fireEvent.change(d.getByLabelText("Perintah"), { target: { value: "php artisan b" } });
    save(d);
    await waitFor(() => expect(posts[0][1]).toEqual({ type: "php", cmd: "php artisan b" }));
    cleanup();
    d = await open("job", "malam");
    fireEvent.click(d.getByRole("button", { name: "Ubah jadwal" }));
    save(d);
    await waitFor(() => expect(posts[1][1]).toEqual({ every: "5m" }));
  });

  it("a worker with a program of its own (made by an app installer): the rest can be changed, the command is left alone", async () => {
    def = { ...base, type: "cmd", cmd: "/w/toko/bin/server --port 3100", schedule: undefined, procs: 1, php: "" };
    const d = await open("worker", "malam");
    expect((d.getByLabelText("Tipe") as HTMLSelectElement).selectedOptions[0].textContent).toBe("Program lain");
    fireEvent.change(d.getByLabelText("Folder kerja"), { target: { value: "/w/lain" } });
    save(d);
    await waitFor(() => expect(posts[0][1]).toEqual({ dir: "/w/lain" }));
  });

  it("a refusal stays in the form together with what was typed", async () => {
    const d = await open("job", "malam");
    refuse = "program tidak ditemukan: phq";
    fireEvent.change(d.getByLabelText("Perintah"), { target: { value: "phq x" } });
    save(d);
    expect(await d.findByText(refuse)).toBeTruthy();
    expect((d.getByLabelText("Perintah") as HTMLInputElement).value).toBe("phq x");
  });

  it("pause, and what a paused task offers", async () => {
    render(<Tasks sub="job" />);
    fireEvent.click(await screen.findByRole("button", { name: "Jeda malam" }));
    await waitFor(() => expect(posts).toEqual([["/api/tasks/job/malam/disable", {}]]));
    expect(await screen.findByText(/malam dijeda.*Nyalakan/)).toBeTruthy();
    cleanup();
    status = "nonaktif";
    def.members = [{ name: "malam", on: false }];
    const d = await open("job", "malam");
    expect(d.getByText("Tugas ini sedang dimatikan dan tetap mati sesudah disimpan.")).toBeTruthy();
    fireEvent.click(d.getByRole("button", { name: "Batal" }));
    expect(await screen.findByRole("button", { name: /Nyalakan\s*malam/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Jeda malam" })).toBeNull();
    expect(screen.getByRole("button", { name: /Log\s*malam/ })).toBeTruthy();
  });

  it("a read-only account cannot open the form: the server keeps the content of a task for admins", async () => {
    setRole("viewer");
    render(<AsViewer><Tasks sub="job" /></AsViewer>);
    await screen.findByRole("button", { name: "Jeda malam" });
    for (const name of ["Jeda malam", "Ubah malam"]) expect(screen.getByRole<HTMLButtonElement>("button", { name }).disabled, name).toBe(true);
  });
});
