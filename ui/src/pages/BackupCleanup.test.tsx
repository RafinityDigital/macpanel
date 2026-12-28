// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

const post = vi.fn(async (..._: unknown[]) => ({}));
let answer: (v: { count: number; kb: number }) => void = () => {};
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  get: (path: string) =>
    path.startsWith("/api/backups/extras-preview")
      ? new Promise((done) => (answer = done))
      : Promise.resolve({ db: { count: 9, kb: 90 }, restore: { count: 0, kb: 0 }, retired: { count: 0, kb: 0 } }),
  post: (...a: unknown[]) => post(...a),
}));

import { setLang } from "../i18n";
import { ExtrasCard } from "./BackupCleanup";

afterEach(cleanup);

it("deletes what was counted, also when the age was changed while it was being counted", async () => {
  setLang("id");
  render(<ExtrasCard />);
  const age = await screen.findByLabelText<HTMLInputElement>(/lebih tua dari/);
  const count = () => screen.getByRole<HTMLButtonElement>("button", { name: /^(Hitung|Menghitung)/ });
  fireEvent.click(count());
  fireEvent.change(age, { target: { value: "0" } }); // everything
  answer({ count: 1, kb: 10 });
  await waitFor(() => expect(count().disabled).toBe(false));
  expect(screen.queryByRole("button", { name: /Hapus 1 item/ })).toBeNull();

  fireEvent.change(age, { target: { value: "30" } });
  fireEvent.click(count());
  answer({ count: 1, kb: 10 });
  fireEvent.click(await screen.findByRole("button", { name: /Hapus 1 item/ }));
  const box = within(await screen.findByRole("dialog"));
  fireEvent.change(box.getByRole("textbox"), { target: { value: "hapus" } });
  fireEvent.click(box.getByRole("button", { name: /Hapus 1 item/ }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/api/backups/extras", { kind: "db", days: 30 }));
});
