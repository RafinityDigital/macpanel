// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Autostart } from "./Autostart";

afterEach(cleanup);

const box = () => screen.getByRole("switch") as HTMLButtonElement;

describe("Docker auto-start switch", () => {
  it("says to a screen reader whether it is on, not only by its color", () => {
    const { rerender } = render(<Autostart on={false} busy={false} onChange={() => {}} />);
    expect(box().getAttribute("aria-checked")).toBe("false");
    rerender(<Autostart on={true} busy={false} onChange={() => {}} />);
    expect(box().getAttribute("aria-checked")).toBe("true");
  });
  it("sends the new value on a click", () => {
    const fn = vi.fn();
    render(<Autostart on={false} busy={false} onChange={fn} />);
    fireEvent.click(box());
    expect(fn).toHaveBeenCalledWith(true);
  });
  it("locked while the status has not been read or while it is working", () => {
    const { rerender } = render(<Autostart on={null} busy={false} onChange={() => {}} />);
    expect(box().disabled).toBe(true);
    rerender(<Autostart on={true} busy={true} onChange={() => {}} />);
    expect(box().disabled).toBe(true);
  });
  it("has the title of the card as its name", () => {
    render(<Autostart on={false} busy={false} onChange={() => {}} />);
    expect(screen.getByRole("switch", { name: /otomatis|automatically/i })).toBeTruthy();
  });
});
