// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import MacosCard from "./MacosCard";

afterEach(cleanup);

it("says which macOS is available, and nothing when there is none", () => {
  const { container, rerender } = render(<MacosCard data={{ version: "27.3", updates: [{ name: "macOS 27.3.1", version: "27.3.1" }], checked: 0 }} />);
  expect(screen.getByRole("heading").textContent).toContain("macOS 27.3.1");
  expect(container.textContent).toContain("27.3.");
  for (const data of [undefined, null, { version: "27.3", updates: [], checked: 1 }]) {
    rerender(<MacosCard data={data} />);
    expect(container.textContent).toBe("");
  }
});

it("counts them when there are several", () => {
  const { container } = render(<MacosCard data={{ version: "27.3", updates: [{ name: "macOS 27.3.1", version: "27.3.1" }, { name: "Safari", version: "27.4" }], checked: 1 }} />);
  expect(screen.getByRole("heading").textContent).toContain("2");
  expect(container.textContent).toContain("macOS 27.3.1, Safari");
});
