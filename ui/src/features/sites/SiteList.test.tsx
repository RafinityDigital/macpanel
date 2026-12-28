// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang, translate } from "../../i18n";

const site = (name: string, mode: string) => ({ name, host: `${name}.lab`, mode, target: "", system: false, enabled: true, http: 200, ms: 1, ssl_days: 90 });
vi.mock("../../api", async (orig) => ({ ...(await orig<object>()), get: async () => ({ sites: [site("a", "statis"), site("b", "kustom"), site("c", "php"), ...Array.from({ length: 12 }, (_, i) => site(`p${i}`, "php"))] }) }));

import { SiteList } from "./SiteList";

beforeEach(() => setLang("en"));
afterEach(() => { cleanup(); setLang("id"); });

it("English: the Type column is translated and the words shown can be searched", async () => {
  render(<SiteList />);
  await screen.findAllByText("a.lab");
  expect([...document.querySelectorAll('td[data-label="Type"]')].map((e) => e.textContent).slice(0, 3)).toEqual(["Static", "Custom", "PHP"]);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "static" } });
  await vi.waitFor(() => expect(document.querySelectorAll("tbody tr").length).toBe(1));
  expect(document.querySelector("tbody .row-link")!.textContent).toBe("a.lab");
});

it("does not claim that sites are only reachable from the tailnet: each can be opened to the internet", () => {
  for (const l of ["id", "en"]) expect(translate(l, "dev.sl.desc", { tld: "lab" })).not.toMatch(/hanya|only/i);
});
