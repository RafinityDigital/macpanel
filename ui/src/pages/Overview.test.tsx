// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

vi.mock("../api", async (real) => ({ ...(await real<typeof import("../api")>()), get: async () => { throw new Error("putus"); } }));
vi.mock("../features/setup/StartCard", () => ({ default: () => <h2>Mulai di sini</h2> }));
import Overview from "./Overview";

afterEach(cleanup);

it("the state of the server is the first heading of the page, the Start here card comes after it", async () => {
  render(<Overview />);
  await screen.findByRole("heading", { level: 1 });
  expect(screen.getAllByRole("heading").slice(0, 2).map((h) => h.tagName)).toEqual(["H1", "H2"]);
  expect(screen.getAllByRole("heading")[1].textContent).toBe("Mulai di sini");
});
