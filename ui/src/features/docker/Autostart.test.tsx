// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Autostart } from "./Autostart";

afterEach(cleanup);

const box = () => screen.getByRole("checkbox") as HTMLInputElement;

describe("Docker auto-start switch", () => {
  it("shows the status as text and not only as a color", () => {
    const { rerender } = render(<Autostart on={false} busy={false} onChange={() => {}} />);
    expect(box().checked).toBe(false);
    expect(screen.getByText(/^(Nonaktif|Off)$/)).toBeTruthy();
    rerender(<Autostart on={true} busy={false} onChange={() => {}} />);
    expect(box().checked).toBe(true);
  });
  it("sends the new value on a click", () => {
    const fn = vi.fn();
    render(<Autostart on={false} busy={false} onChange={fn} />);
    fireEvent.click(screen.getByRole("checkbox"));
    expect(fn).toHaveBeenCalledWith(true);
  });
  it("locked while the status has not been read or while it is working", () => {
    const { rerender } = render(<Autostart on={null} busy={false} onChange={() => {}} />);
    expect(box().disabled).toBe(true);
    rerender(<Autostart on={true} busy={true} onChange={() => {}} />);
    expect(box().disabled).toBe(true);
  });
  it("has a label connected to the checkbox", () => {
    render(<Autostart on={false} busy={false} onChange={() => {}} />);
    expect(screen.getByLabelText(/otomatis|automatically/i)).toBeTruthy();
  });
});
