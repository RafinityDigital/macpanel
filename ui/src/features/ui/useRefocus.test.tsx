// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { useRefocus } from "./useRefocus";

function Page({ busy, cleared = false }: { busy: boolean; cleared?: boolean }) {
  useRefocus();
  return (
    <>
      <form>
        <input aria-label="sandi" placeholder="sandi" disabled={busy} />
        <button disabled={busy || cleared}>Kirim</button>
      </form>
      <button>Lain</button>
    </>
  );
}

const btn = () => screen.getByRole("button", { name: "Kirim" });
/** jsdom does not take the focus away from a disabled control; a real browser drops it to <body>. */
const drop = () => (document.activeElement as HTMLElement).blur();
const settle = () => act(async () => { await Promise.resolve(); });

describe("focus after a control was disabled while processing", () => {
  afterEach(cleanup);

  it("returns to the pressed button", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    drop();
    expect(document.activeElement).toBe(document.body);
    rerender(<Page busy={false} />);
    await settle();
    expect(document.activeElement).toBe(btn());
  });

  it("goes to the form field when the button stays disabled because the field was cleared", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    drop();
    rerender(<Page busy={false} cleared />);
    await settle();
    expect(document.activeElement).toBe(screen.getByLabelText("sandi"));
  });

  it("does not steal the focus from a user who has moved on", async () => {
    const { rerender } = render(<Page busy={false} />);
    btn().focus();
    rerender(<Page busy />);
    await settle();
    screen.getByRole("button", { name: "Lain" }).focus();
    rerender(<Page busy={false} />);
    await settle();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Lain" }));
  });
});
