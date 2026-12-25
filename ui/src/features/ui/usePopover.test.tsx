// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { useState } from "react";
import { usePopover } from "./usePopover";

afterEach(cleanup);

function Menu({ id }: { id: string }) {
  const [open, setOpen] = useState(false);
  const [step, setStep] = useState(0);
  const { box, btn } = usePopover(open, () => setOpen(false));
  return (
    <div ref={box}>
      <button ref={btn} id={`${id}-btn`} onClick={() => setOpen((o) => !o)}>{id}</button>
      {open && (
        <div id={`${id}-pop`} data-pop tabIndex={-1}>
          {step === 0 && <button id={`${id}-ask`} onClick={() => setStep(1)}>kosongkan</button>}
          {step === 1 && <button id={`${id}-no`} data-autofocus onClick={() => setStep(2)}>batal</button>}
        </div>
      )}
    </div>
  );
}
const el = (id: string) => document.getElementById(id) as HTMLElement;
const openBy = (id: string) => { el(`${id}-btn`).focus(); fireEvent.click(el(`${id}-btn`)); };

it("focus that leaves closes the popover, so two popovers never overlap", () => {
  render(<><Menu id="a" /><Menu id="b" /></>);
  openBy("a");
  el("a-ask").focus();
  expect(el("a-pop")).toBeTruthy();
  openBy("b"); // Tab to the next button, then Enter
  expect(el("a-pop")).toBeNull();
  expect(el("b-pop")).toBeTruthy();
});

it("Esc closes it and returns the focus to its button; a click outside closes it too", () => {
  render(<><Menu id="a" /><p id="luar">x</p></>);
  openBy("a");
  el("a-ask").focus();
  fireEvent.keyDown(document.activeElement!, { key: "Escape" });
  expect(el("a-pop")).toBeNull();
  expect(document.activeElement).toBe(el("a-btn"));
  openBy("a");
  fireEvent.mouseDown(el("luar"));
  expect(el("a-pop")).toBeNull();
});

it("a button that disappears after being pressed does not drop the focus to body", async () => {
  render(<Menu id="a" />);
  openBy("a");
  el("a-ask").focus();
  fireEvent.click(el("a-ask"));
  await waitFor(() => expect(document.activeElement).toBe(el("a-no"))); // its replacement, marked with data-autofocus
  fireEvent.click(el("a-no"));
  await waitFor(() => expect(document.activeElement).toBe(el("a-pop"))); // no replacement: the popover itself
});
