// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";

let keys: Record<string, CfgKey[]> = {};
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let ended = 0;
let finish: ((j: { status: string; output: string }) => void) | undefined;
let refuse = "";

vi.mock("../../api", async (orig) => ({
  ...(await orig<typeof import("../../api")>()),
  get: async (u: string) => {
    asked.push(u);
    const k = keys[u.replace("/api/dbcfg/", "")];
    if (!k) throw new Error(`mock: ${u}`);
    return { keys: k };
  },
  post: async (url: string, body: unknown) => {
    posts.push({ url, body });
    if (refuse) throw new Error(refuse);
    return { job: 1 };
  },
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), trackJob: (_: number, __: string, done: typeof finish) => { finish = done; }, useEnded: () => ended }));

import DbConfig from "../../pages/DbConfig";
import { setLang, t } from "../../i18n";
import { setRole } from "../../role";
import type { CfgKey } from "./slow";

const FILE = "/opt/homebrew/var/mysql/macpanel-slow.log";
const conf = (o: { log?: Partial<CfgKey>; limit?: Partial<CfgKey> } = {}): CfgKey[] => [
  { key: "max_connections", value: "", live: "151", hint: "10-2000" },
  { key: "slow_query_log", value: "", live: "0", hint: "0 / 1", ...o.log },
  { key: "long_query_time", value: "", live: "10.000000", hint: "", default: "0.5", ...o.limit },
];
const open = async (engine: "mysql" | "mariadb", k: CfgKey[]) => {
  keys = { mariadb: conf(), [engine]: k };
  render(<DbConfig />);
  await screen.findByLabelText("max_connections");
  if (engine === "mysql") {
    fireEvent.click(document.getElementById("tab-mysql")!);
    await screen.findByRole("switch");
  }
};
const theSwitch = () => screen.getByRole<HTMLButtonElement>("switch", { name: t("db.cfg.log.t") });
const limit = () => screen.getByLabelText<HTMLInputElement>(`${t("db.cfg.log.limit")} long_query_time`);
const save = async () => { await act(async () => { fireEvent.submit(document.querySelector("form")!); }); };
const button = () => document.querySelector<HTMLButtonElement>("button.btn-primary")!;

beforeEach(() => { asked = []; posts = []; ended = 0; finish = undefined; refuse = ""; setLang("id"); setRole("admin"); });
afterEach(() => { cleanup(); setRole("admin"); });

describe("the log file of MySQL", () => {
  it("is one switch, and says nothing about danger while it is off", async () => {
    await open("mysql", conf({ log: { file: FILE } }));
    expect(theSwitch().getAttribute("aria-checked")).toBe("false");
    expect(document.body.textContent).toContain(FILE);
    expect(screen.queryByText(t("db.cfg.log.warn"))).toBeNull();
    expect(screen.queryByLabelText("slow_query_log")).toBeNull();
    expect(screen.queryByLabelText("long_query_time")).toBeNull();
    expect(button().disabled).toBe(true);
  });

  it("warns and shows the limit before anything is saved, and only Save sends it", async () => {
    await open("mysql", conf({ log: { file: FILE } }));
    fireEvent.click(theSwitch());
    expect(screen.getAllByText(t("db.cfg.log.warn"))).toHaveLength(1);
    expect(limit().value).toBe("0,5");
    expect(document.body.textContent).toContain("Aktif sekarang: 10 detik");
    expect(button().textContent).toBe(t("db.cfg.saveRestartN", { count: 2 }));
    expect(posts).toEqual([]);
    await save();
    expect(posts).toEqual([{ url: "/api/dbcfg/mysql", body: { values: { slow_query_log: "1", long_query_time: "0.5" } } }]);
  });

  it("switched on and off again: nothing to save", async () => {
    await open("mysql", conf());
    fireEvent.click(theSwitch());
    fireEvent.click(theSwitch());
    expect(button().disabled).toBe(true);
    expect(screen.queryByText(t("db.cfg.log.warn"))).toBeNull();
  });

  it("turning it off sends only that", async () => {
    await open("mysql", conf({ log: { value: "1", live: "1" }, limit: { value: "2", live: "2.000000", default: "2" } }));
    expect(theSwitch().getAttribute("aria-checked")).toBe("true");
    expect(screen.getByText(t("db.cfg.log.warn"))).toBeTruthy();
    fireEvent.change(limit(), { target: { value: "5" } });
    fireEvent.click(theSwitch());
    await save();
    expect(posts).toEqual([{ url: "/api/dbcfg/mysql", body: { values: { slow_query_log: "0" } } }]);
  });

  it("takes 0,3 the way the hint writes it", async () => {
    await open("mysql", conf({ log: { value: "1", live: "1" }, limit: { live: "0.500000" } }));
    expect(document.body.textContent).toContain("0,1 sampai 60. Aktif sekarang: 0,5 detik");
    fireEvent.change(limit(), { target: { value: " 0,3 " } });
    await save();
    expect(posts).toEqual([{ url: "/api/dbcfg/mysql", body: { values: { long_query_time: "0.3" } } }]);
  });

  it.each([["mysql", "abc"], ["mysql", "0"], ["mysql", "70"], ["mysql", "1,55"], ["mariadb", "0.05"]] as const)("%s: a limit of %s is refused at the field, with what fits", async (engine, value) => {
    await open(engine, conf({ log: { value: "1", live: "1" } }));
    const el = engine === "mysql" ? limit() : screen.getByLabelText<HTMLInputElement>("long_query_time");
    fireEvent.change(el, { target: { value } });
    fireEvent.blur(el);
    expect(el.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(el.getAttribute("aria-describedby")!)!.textContent).toBe(t("db.cfg.log.bad"));
    expect(button().disabled).toBe(true);
    await save();
    expect(posts).toEqual([]);
    fireEvent.change(el, { target: { value: "60" } });
    expect(el.getAttribute("aria-invalid")).toBe("false");
    expect(button().disabled).toBe(false);
  });

  it("an old limit of 0 is named, in the same message", async () => {
    await open("mysql", conf({ log: { value: "1", live: "1" }, limit: { value: "0", live: "0.000000" } }));
    expect(screen.getAllByRole("status").filter((e) => e.classList.contains("alert-warn"))).toHaveLength(1);
    expect(document.body.textContent).toContain(t("db.cfg.log.all"));
  });

  it("shows what the server does, not what the file of the panel says", async () => {
    await open("mysql", conf({ log: { value: "", live: "1" } }));
    expect(theSwitch().getAttribute("aria-checked")).toBe("true");
  });
});

describe("deleting the log file of MySQL", () => {
  const SIZE = 12_400_000;
  const del = () => screen.queryByRole<HTMLButtonElement>("button", { name: t("db.cfg.log.del") });
  const dialog = async () => {
    fireEvent.click(del()!);
    return within(await screen.findByRole("dialog"));
  };

  it("is offered with its size as long as there is something in it, also when the recording is off", async () => {
    for (const live of ["0", "1"]) {
      await open("mysql", conf({ log: { file: FILE, live, size: SIZE } }));
      expect(document.body.textContent).toContain("Berkas log dan arsipnya: 12,4 MB");
      expect(del()!.type).toBe("button");
      cleanup();
    }
    await open("mysql", conf({ log: { file: FILE, live: "1" } }));
    expect(del()).toBeNull();
    cleanup();
    await open("mariadb", conf({ log: { live: "1", size: SIZE } }));
    expect(del()).toBeNull(); // its card empties the list and the file at once
  });

  it("says which file goes, and that MySQL goes on writing", async () => {
    await open("mysql", conf({ log: { file: FILE, live: "1", size: SIZE } }));
    let d = await dialog();
    expect(d.getByText(new RegExp(FILE)).textContent).toContain("(12,4 MB) dihapus dan tidak bisa dikembalikan");
    expect(d.getByText(t("db.cfg.log.stays"))).toBeTruthy();
    cleanup();
    await open("mysql", conf({ log: { file: FILE, live: "0", size: SIZE } }));
    d = await dialog();
    expect(d.queryByText(t("db.cfg.log.stays"))).toBeNull();
  });

  it("waits for the typed name, and Cancel sends nothing: not the settings behind it either", async () => {
    await open("mysql", conf({ log: { file: FILE, size: SIZE } }));
    fireEvent.click(theSwitch()); // a change that was not saved
    const d = await dialog();
    const go = d.getByRole<HTMLButtonElement>("button", { name: t("db.cfg.log.del") });
    expect(go.disabled).toBe(true);
    fireEvent.change(d.getByRole("textbox"), { target: { value: "mariadb" } });
    expect(go.disabled).toBe(true);
    await act(async () => { fireEvent.click(d.getByRole("button", { name: t("common.cancel") })); });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(posts).toEqual([]);
    expect(theSwitch().getAttribute("aria-checked")).toBe("true");
  });

  it("deletes, says so, and leaves a change that was not saved", async () => {
    await open("mysql", conf({ log: { file: FILE, size: SIZE } }));
    fireEvent.click(theSwitch());
    const d = await dialog();
    fireEvent.change(d.getByRole("textbox"), { target: { value: "mysql" } });
    await act(async () => { fireEvent.click(d.getByRole("button", { name: t("db.cfg.log.del") })); });
    expect(posts).toEqual([{ url: "/api/db/mysql/slow", body: { action: "clear-log", confirm: "mysql" } }]);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(del()!.disabled).toBe(true);
    expect(button().disabled).toBe(true);
    expect(button().textContent).toBe(t("db.cfg.saveRestartN", { count: 2 })); // not "Saving"
    act(() => finish!({ status: "ok", output: "OK: berkas log query lambat MySQL dihapus (11.8 MB)" }));
    expect(screen.getByText(t("db.cfg.log.gone"))).toBeTruthy();
    expect(button().disabled).toBe(false);
  });

  it("a refusal stays in the dialog, and a failed job says why in the language of the interface", async () => {
    setLang("en");
    await open("mysql", conf({ log: { file: FILE, size: SIZE } }));
    refuse = "no";
    let d = await dialog();
    fireEvent.change(d.getByRole("textbox"), { target: { value: "mysql" } });
    await act(async () => { fireEvent.click(d.getByRole("button", { name: t("db.cfg.log.del") })); });
    expect(d.getByRole("alert").textContent).toBe("no");
    refuse = "";
    await act(async () => { fireEvent.click(d.getByRole("button", { name: t("db.cfg.log.del") })); });
    act(() => finish!({ status: "gagal", output: `macpanel: ${FILE} adalah tautan atau milik akun lain, jadi tidak dihapus dari sini` }));
    expect(screen.getByRole("alert").textContent).toContain(`${FILE} is a link or belongs to another account`);
  });
});

describe("the recording of MariaDB", () => {
  it("is only shown here, with the way to its card", async () => {
    await open("mariadb", conf({ log: { live: "1" } }));
    expect(screen.queryByRole("switch")).toBeNull();
    expect(screen.queryByLabelText("slow_query_log")).toBeNull();
    expect(document.body.textContent).toContain(t("db.cfg.rec.on"));
    const card = document.createElement("span");
    card.id = "lambat";
    card.scrollIntoView = vi.fn();
    document.body.append(card);
    fireEvent.click(screen.getByRole("button", { name: t("db.cfg.rec.open") }));
    expect(card.scrollIntoView).toHaveBeenCalled();
    card.remove();
    expect(posts).toEqual([]);
  });

  it("its limit stays here", async () => {
    await open("mariadb", conf());
    fireEvent.change(screen.getByLabelText("long_query_time"), { target: { value: "2" } });
    await save();
    expect(posts).toEqual([{ url: "/api/dbcfg/mariadb", body: { values: { long_query_time: "2" } } }]);
  });

  it("is read again when the card has changed it", async () => {
    keys = { mariadb: conf() };
    const { rerender } = render(<DbConfig />);
    expect(await screen.findByText(new RegExp(t("db.cfg.rec.off")))).toBeTruthy();
    keys = { mariadb: conf({ log: { live: "1" } }) };
    ended = 1;
    rerender(<DbConfig />);
    await waitFor(() => expect(document.body.textContent).toContain(t("db.cfg.rec.on")));
  });

  it("a read-only account sees how it stands, without the card it cannot open", async () => {
    setRole("viewer");
    await open("mariadb", conf());
    expect(document.body.textContent).toContain(t("db.cfg.rec.off"));
    expect(screen.queryByRole("button", { name: t("db.cfg.rec.open") })).toBeNull();
  });
});
