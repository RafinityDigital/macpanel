// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { setLang } from "../../i18n";
import { ShowButton } from "./ShowButton";

afterEach(cleanup);

it("says what it does, and holds the other word so that its width stays the same", () => {
  setLang("id");
  const set = vi.fn();
  const view = render(<ShowButton show={false} set={set} of="JWT_SECRET" />);
  const b = screen.getByRole("button", { name: /^Tampilkan\s*JWT_SECRET$/ });
  expect([b.dataset.other, b.getAttribute("aria-pressed")]).toEqual(["Sembunyikan", "false"]);
  fireEvent.click(b);
  expect(set).toHaveBeenCalledWith(true);
  view.rerender(<ShowButton show set={set} />);
  expect([screen.getByRole("button", { name: "Sembunyikan" }).dataset.other, b.getAttribute("aria-pressed")]).toEqual(["Tampilkan", "true"]);
});
