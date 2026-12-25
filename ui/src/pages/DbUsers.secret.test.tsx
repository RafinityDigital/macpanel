// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { SecretDialog } from "./DbUsers";
import { setLang } from "../i18n";

const show = () => {
  const onClose = vi.fn();
  render(<SecretDialog title="Akun hadi dibuat" label="Kata sandi sementara" value="contoh-Sandi-01" onClose={onClose} />);
  return onClose;
};
const esc = () => fireEvent.keyDown(document, { key: "Escape" });

beforeEach(() => setLang("id"));
afterEach(cleanup);

it("not copied yet: Escape warns first, the second attempt closes", () => {
  const onClose = show();
  esc();
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByText(/Belum disalin/)).toBeTruthy();
  esc();
  expect(onClose).toHaveBeenCalledTimes(1);
});

it("already copied: Escape closes right away", async () => {
  Object.defineProperty(navigator, "clipboard", { value: { writeText: async () => {} }, configurable: true });
  const onClose = show();
  fireEvent.click(screen.getByRole("button", { name: /Kata sandi sementara/ }));
  await screen.findByRole("status");
  await vi.waitFor(() => expect(document.querySelector("p.small[role=status]")).toBeTruthy());
  esc();
  expect(onClose).toHaveBeenCalledTimes(1);
});
