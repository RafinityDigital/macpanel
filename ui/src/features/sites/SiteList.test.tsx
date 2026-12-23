// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";

const site = (name: string, mode: string) => ({ name, host: `${name}.lab`, mode, target: "", system: false, enabled: true, http: 200, ms: 1, ssl_days: 90 });
vi.mock("../../api", async (orig) => ({ ...(await orig<object>()), get: async () => ({ sites: [site("a", "statis"), site("b", "kustom"), site("c", "php"), ...Array.from({ length: 12 }, (_, i) => site(`p${i}`, "php"))] }) }));

import { SiteList } from "./SiteList";

beforeEach(() => setLang("en"));
afterEach(() => { cleanup(); setLang("id"); });

it("bahasa Inggris: kolom Jenis diterjemahkan dan kata yang tampil bisa dicari", async () => {
  render(<SiteList />);
  await screen.findAllByText("a.lab");
  expect([...document.querySelectorAll('td[data-label="Type"]')].map((e) => e.textContent).slice(0, 3)).toEqual(["Static", "Custom", "PHP"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "static" } });
  await vi.waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(1));
  expect(document.querySelector("tbody .row-link")!.textContent).toBe("a.lab");
});
