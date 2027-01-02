// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let gets: Record<string, unknown> = {};

vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (u: string) => {
    const v = gets[u.split("?")[0]];
    if (v === undefined) throw new Error(`mock: ${u}`);
    return v;
  },
}));

import { setLang, t } from "../i18n";
import { clearSharedPolls } from "../sharedPoll";
import { InstallModal } from "./Installer";

const svc = (id: string, state: string) => ({ id, label: id, group: "Database", kind: "", version: "1", state, port: 1, installed: state !== "not_installed", ctl: true, optional: false, desc: "", has_log: false });
const open = (mariadb: string, mysql: string) => {
  gets["/api/services"] = { services: [svc("mariadb", mariadb), svc("mysql", mysql)] };
  render(<InstallModal onClose={() => {}} onDone={() => {}} />);
};
const db = () => screen.getByLabelText(t("ops.in.database")) as HTMLSelectElement;
const go = () => screen.getByRole("button", { name: t("apps.install") }) as HTMLButtonElement;

beforeEach(() => {
  gets = { "/api/php": { php: [{ version: "8.4", installed: true }] }, "/api/php/default": { default: "8.4", installed: ["8.4"] }, "/api/runtime": { runtimes: [] } };
  clearSharedPolls();
  setLang("id");
});
afterEach(cleanup);

it("Quick install picks the engine that is running, not one that is merely installed", async () => {
  open("stopped", "running");
  await waitFor(() => expect(db().value).toBe("mysql"));
  expect(db().options[0].disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("Nama situs"), { target: { value: "toko" } });
  expect(go().disabled).toBe(false);
});

it("Quick install says from the start when no database server is running", async () => {
  open("stopped", "not_installed");
  expect(await screen.findByText(new RegExp(t("ops.in.noDb").slice(0, 40)))).toBeTruthy();
  expect(go().disabled).toBe(true);
});
