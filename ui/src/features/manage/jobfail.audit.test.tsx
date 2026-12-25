// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};
let output = "";

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
  post: async () => ({ job: 1 }),
}));
vi.mock("../../jobs", async (orig) => ({
  ...(await orig<typeof import("../../jobs")>()),
  trackJob: (_id: number, _label: string, done: (j: { status: string; output: string }) => void) => done({ status: "gagal", output }),
}));

import { setLang, t } from "../../i18n";
import DbConfig from "../../pages/DbConfig";
import Deploy from "../../pages/Deploy";
import { jobFail } from "./text";

beforeEach(() => {
  gets = {};
  setLang("id");
});
afterEach(cleanup);

const log = Array.from({ length: 900 }, (_, i) => `memulihkan tabel ${i}`).join("\n");

it("database settings that could not be saved: the reason is one sentence, not the whole log", async () => {
  output = `${log}\nlab: cakram penuh\n`;
  gets["/api/services"] = { services: [{ id: "mariadb", label: "MariaDB", state: "running", installed: true }] };
  gets["/api/dbcfg/mariadb"] = { keys: [{ key: "max_connections", value: "", live: "151", hint: "10-2000" }] };
  render(<DbConfig />);
  fireEvent.change(await screen.findByLabelText("max_connections"), { target: { value: "200" } });
  fireEvent.submit(document.querySelector("form")!);
  const box = await waitFor(() => document.querySelector(".alert") ?? Promise.reject(new Error("pesan belum tampil")));
  expect(box.textContent).toBe(`Cakram penuh. ${t("manage.job.fullLog")}`);
});

it("without a lab line the last line is used, and empty output still gets a sentence", () => {
  expect(jobFail(`${log}\nERROR 1064 (42000): kueri salah`, "Gagal.")).toBe(`ERROR 1064 (42000): kueri salah. ${t("manage.job.fullLog")}`);
  expect(jobFail("", "Pemulihan gagal.")).toBe(`Pemulihan gagal. ${t("manage.job.fullLog")}`);
});

it("Deploy: lab's refusal line in the output follows the UI language, lines of other tools stay intact", async () => {
  setLang("en");
  output = "composer: Nothing to install\nlab: situs tidak ada\n";
  gets["/api/sites/toko/deploy"] = { dir: "/srv/www/toko", php: "8.4", steps: [{ id: "composer", label: "composer install" }], git: null };
  gets["/api/sites/toko/hook"] = { configured: false };
  render(<Deploy name="toko" />);
  const box = await screen.findAllByRole("checkbox");
  if (!(box[0] as HTMLInputElement).checked) fireEvent.click(box[0]);
  fireEvent.click(await screen.findByRole("button", { name: t("ops.dp.run", { n: 1 }) }));
  const pre = await screen.findByLabelText(t("ops.dp.outputAria"));
  expect(pre.textContent).toContain("composer: Nothing to install");
  expect(pre.textContent).not.toContain("situs tidak ada");
});
