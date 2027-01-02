// @vitest-environment jsdom
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { ApiError } from "../../api";
import { setLang } from "../../i18n";
import { Field, Form, FormEnd, Send, unless, useReply } from "../../ui";

let answer: () => Promise<unknown>;
const sent = vi.fn();
beforeEach(() => { setLang("id"); sent.mockClear(); answer = async () => ({}); });
afterEach(() => { cleanup(); setLang("id"); });

/** Two fields with the rules that most forms have: a name that is checked while typing, a code that is checked when it is left. */
function Sample() {
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const said = useReply<"name">({ name: ["err.accounts.name_already_taken"] });
  const send = async () => {
    sent();
    setBusy(true);
    said.clear();
    try { await answer(); } catch (e) { said.fail(e); }
    setBusy(false);
  };
  return (
    <Form onSubmit={send}>
      <Field label="Nama" hint="Huruf kecil." need={!name} err={unless(name, /^[a-z]+$/, "Hanya huruf kecil.")} reply={said.at("name")}>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} placeholder="toko" value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Kode (opsional)" err={unless(code, /^\d{6}$/, "Kodenya belum utuh.")} late>
        {(id, dd, bad) => <input id={id} aria-describedby={dd} aria-invalid={bad} placeholder="123456" value={code} onChange={(e) => setCode(e.target.value)} />}
      </Field>
      {said.rest && <p role="alert">{said.rest}</p>}
      <FormEnd><Send busy={busy}>Simpan</Send></FormEnd>
    </Form>
  );
}
const box = (label: string) => screen.getByLabelText<HTMLInputElement>(label);
const type = (label: string, value: string) => fireEvent.change(box(label), { target: { value } });
/** What a screen reader gets with a control, and whether the control is red. */
const below = (el: HTMLElement) => { const p = document.getElementById(el.getAttribute("aria-describedby")!)!; return [(p.querySelector("span") ?? p).textContent, el.getAttribute("aria-invalid"), p.classList.contains("field-err")]; };
const go = () => screen.getByRole<HTMLButtonElement>("button", { name: "Simpan" });
const why = () => [go().disabled, below(go())[0]];

it("empty and untouched is not wrong: the hint says Required, and the button says what is missing", () => {
  render(<Sample />);
  expect(below(box("Nama"))).toEqual(["Wajib diisi. Huruf kecil.", "false", false]);
  expect(why()).toEqual([true, "Belum lengkap: nama."]);
  fireEvent.blur(box("Nama"));
  expect(below(box("Nama"))[2]).toBe(false);
});

it("a wrong value is red at once, with the reason in the place of the hint", () => {
  render(<Sample />);
  type("Nama", "Toko");
  expect(below(box("Nama"))).toEqual(["Hanya huruf kecil.", "true", true]);
  expect(why()).toEqual([true, "Belum lengkap: nama yang benar."]);
  type("Nama", "toko");
  expect(below(box("Nama"))).toEqual(["Huruf kecil.", "false", false]);
  expect(why()).toEqual([false, "Isian sudah lengkap."]);
});

it("a value that may become right by typing on waits until the field is left", () => {
  render(<Sample />);
  type("Nama", "toko");
  type("Kode (opsional)", "12");
  expect(box("Kode (opsional)").getAttribute("aria-invalid")).toBe("false");
  expect(why()).toEqual([true, "Belum lengkap: kode yang benar."]);
  fireEvent.blur(box("Kode (opsional)"));
  expect(below(box("Kode (opsional)"))).toEqual(["Kodenya belum utuh.", "true", true]);
});

it("Enter while something is missing sends nothing and goes to the first field that needs something", () => {
  render(<Sample />);
  type("Kode (opsional)", "12");
  box("Kode (opsional)").focus();
  fireEvent.keyDown(box("Kode (opsional)"), { key: "Enter" });
  expect(document.activeElement).toBe(box("Nama"));
  expect(box("Kode (opsional)").getAttribute("aria-invalid")).toBe("true"); // now nothing is kept back any more
  expect(sent).not.toHaveBeenCalled();
});

it("what the server says about one field is shown there and takes the focus, until the value changes", async () => {
  answer = async () => { throw new ApiError(400, "x", { error: "nama itu sudah dipakai", code: "err.accounts.name_already_taken" }); };
  render(<Sample />);
  type("Nama", "toko");
  await act(async () => void fireEvent.click(go()));
  expect(below(box("Nama"))).toEqual(["Nama sudah dipakai.", "true", true]);
  expect(document.activeElement).toBe(box("Nama"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(go().disabled).toBe(false); // the same name may be free by now
  type("Nama", "tokodua");
  expect(below(box("Nama"))[2]).toBe(false);
});

it("any other error stays above the buttons, and no field turns red", async () => {
  answer = async () => { throw new ApiError(502, "x", { error: "panel gagal menyimpan" }); };
  render(<Sample />);
  type("Nama", "toko");
  await act(async () => void fireEvent.click(go()));
  expect(screen.getByRole("alert").textContent).toMatch(/gagal menyimpan/i);
  expect(box("Nama").getAttribute("aria-invalid")).toBe("false");
});

it("says the same in English", () => {
  setLang("en");
  render(<Sample />);
  expect(below(box("Nama"))[0]).toBe("Required. Huruf kecil.");
  expect(why()).toEqual([true, "Still needed: nama."]);
});
