// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

let dumps: { file: string; at: number; size: number }[] = [];
let sent: (v: { file: string }) => void = () => {};

vi.mock("../api", async (orig) => ({
  ...(await orig<typeof import("../api")>()),
  get: async (u: string) => {
    if (u === "/api/db") return { databases: { mariadb: ["toko_db"], mysql: [], pgsql: [] }, system: [] };
    if (u.endsWith("/dumps")) return { dumps };
    throw new Error(`mock: ${u}`);
  },
  upload: () => new Promise((ok) => { sent = ok; }),
}));

import { setLang, t } from "../i18n";
import { setRole } from "../role";
import { clearSharedPolls } from "../sharedPoll";
import Databases from "./Databases";

const go = () => [...document.querySelectorAll<HTMLButtonElement>("[role=dialog] button")].find((b) => b.textContent === t("db.restore"))!;
const reason = () => document.getElementById(go().getAttribute("aria-describedby")!)!.textContent;
const choose = () => act(async () => void fireEvent.change(screen.getByLabelText(t("db.rs.upload")), { target: { files: [new File(["x"], "toko.sql")] } }));
const open = async () => {
  render(<Databases />);
  const b = await screen.findByRole("button", { name: /^\s*Pulihkan\s*toko_db$/ });
  await act(async () => void fireEvent.click(b));
};

beforeEach(() => { dumps = []; setLang("id"); setRole("admin"); clearSharedPolls(); });
afterEach(cleanup);

it.each([0, 1])("while a dump is uploaded the button says why it waits, in the same place (%i dumps before)", async (n) => {
  dumps = [{ file: "lama.sql.gz", at: 1, size: 5 }].slice(0, n);
  await open();
  expect(reason()).toBe(n ? t("form.ready") : t("form.lacks", { what: t("db.rs.lack") }));
  const before = document.querySelectorAll("[role=dialog] p").length;
  await choose();
  expect(go().disabled).toBe(true);
  expect(reason()).toBe(t("db.rs.uploading"));
  expect(document.querySelectorAll("[role=dialog] p")).toHaveLength(before);
  dumps = [{ file: "baru.sql.gz", at: 2, size: 9 }, ...dumps];
  await act(async () => sent({ file: "baru.sql.gz" }));
  expect(reason()).toBe(t("form.ready"));
  expect(go().disabled).toBe(false);
});
