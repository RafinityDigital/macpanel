// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

let keys: Record<string, CfgKey[]> = {};
let asked: string[] = [];
let posts: { url: string; body: unknown }[] = [];
let ended = 0;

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
    return { job: 1 };
  },
}));
vi.mock("../../jobs", async (orig) => ({ ...(await orig<typeof import("../../jobs")>()), trackJob: () => {}, useEnded: () => ended }));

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

beforeEach(() => { asked = []; posts = []; ended = 0; setLang("id"); setRole("admin"); });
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
