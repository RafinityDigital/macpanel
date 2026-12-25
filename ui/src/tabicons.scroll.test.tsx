// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/react";
import { Tabs } from "./ui";

afterEach(cleanup);

describe("Tabs with scroll arrows", () => {
  it("the right arrow scrolls the row to the right, the left arrow to the left, and both are outside the keyboard Tab order", () => {
    const { container } = render(<Tabs tabs={[{ id: "a", label: "A" }, { id: "b", label: "B" }]} value="a" onChange={() => {}} label="x" />);
    const row = container.querySelector<HTMLElement>(".tabs")!;
    const by = vi.fn();
    row.scrollBy = by as unknown as typeof row.scrollBy;
    Object.defineProperty(row, "clientWidth", { value: 400, configurable: true });
    const next = container.querySelector<HTMLButtonElement>(".scroll-next")!;
    const prev = container.querySelector<HTMLButtonElement>(".scroll-prev")!;
    expect(next.tabIndex).toBe(-1);
    expect(prev.tabIndex).toBe(-1);
    fireEvent.click(next);
    expect(by.mock.calls[0][0].left).toBeGreaterThan(0);
    fireEvent.click(prev);
    expect(by.mock.calls[1][0].left).toBeLessThan(0);
    expect(container.querySelectorAll("[role=tab]")).toHaveLength(2); // arrows are not tabs
  });
});
