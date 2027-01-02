// Forms guard: how a form says what is wrong lives in features/ui/form.tsx (rules: docs/DESIGN.md, section "Formulir"). A page that goes around it gets a red
// border without a reason, a message in the language of the browser, or a button that is disabled without saying why. Scans the source, so a new form fails here.
import { parseAst } from "vite";
import { describe, expect, it } from "vitest";

const sources = import.meta.glob(["./**/*.tsx", "!./**/*.test.tsx", "!./features/ui/form.tsx"], { query: "?raw", import: "default", eager: true }) as Record<string, string>;

/** Controls that are not a field of a form, each with its reason. "file" or "file: part of the tag". */
const NOT_A_FIELD: Record<string, string> = {
  "./features/accounts/PickList.tsx": "searches in the list next to it; any text is fine",
  "./features/sites/ConfigEditor.tsx": "a whole file; nginx checks it and its answer has many lines",
  "./features/sites/SettingsForm.tsx": "rewrite rules are rows of a table: the red border is in the cell, the reason is next to the button",
  "./features/sites/AppSetup.tsx: k.secret": "a row per variable of .env; the label is the name of the variable",
};
/** Fields in which nothing can be wrong: any text is fine, or the browser only gives valid values. */
const ANY_TEXT: Record<string, string> = {
  "./features/roles/RolePage.tsx: roles.descPh": "a description in any words; the field stops at 120 characters",
};
/** Main buttons that are disabled for a reason that the scan cannot see. */
const SAYS_WHY: Record<string, string> = {
  "./features/clean/CleanSection.tsx: setCareful": "a row: the lock or the mark \"protected\" next to it says why",
  "./features/restore/Kept.tsx": "the page is at work: a check or a restore is running",
};

/** States in which the button, or the card around it, is at work or still loading; that needs no reason. */
const BUSY = /^(!!)?(busy|sending|saving|working|running|checking|installing|wait|blockedBusy|jobActive|q\.loading)( !== ""|\.has\(.*\)|\(.*\))?$/;
const atWork = (disabled: string) => disabled.split(" || ").every((x) => BUSY.test(x));
const CHOICE = /^(checkbox|radio|file|color|search|hidden)$/;

interface El { tag: string; text: string; line: number; attrs: Map<string, string>; up: El[]; params: string[] }

/** Every JSX element with the elements around it; `params`: the names that the nearest Field gives to its control. */
function elements(src: string): El[] {
  const out: El[] = [];
  const go = (x: any, up: El[], params: string[]): void => {
    if (Array.isArray(x)) return x.forEach((y) => go(y, up, params));
    if (!x || typeof x !== "object") return;
    if (x.type === "JSXElement") {
      const open = x.openingElement;
      const attrs = new Map<string, string>(open.attributes.map((a: any) => (a.type === "JSXSpreadAttribute" ? [`...${src.slice(a.argument.start, a.argument.end)}`, ""] : [src.slice(a.name.start, a.name.end), !a.value ? "true" : a.value.type === "JSXExpressionContainer" ? src.slice(a.value.expression.start, a.value.expression.end) : String(a.value.value)])));
      const el: El = { tag: src.slice(open.name.start, open.name.end), text: src.slice(open.start, open.end), line: src.slice(0, open.start).split("\n").length, attrs, up, params };
      out.push(el);
      go(open.attributes, [el, ...up], params);
      return go(x.children, [el, ...up], el.tag === "Field" ? [] : params);
    }
    const mine = x.type === "ArrowFunctionExpression" && up[0]?.tag === "Field" && params.length === 0 ? x.params.map((p: any) => p.name ?? "") : params;
    for (const k of Object.keys(x)) if (k !== "type") go(x[k], up, mine);
  };
  go(parseAst(src, { lang: "tsx" }).body, [], []);
  return out;
}

/** A Field that can be wrong. The checks that several fields share are spread: {...typedAgain(typed, word)}. */
const canFail = (f: El) => ["need", "err", "reply"].some((a) => f.attrs.has(a)) || [...f.attrs.keys()].some((a) => a.startsWith("..."));

function problems(file: string, src: string): string[] {
  const bad: string[] = [];
  const known = (list: Record<string, string>, el: El) => Object.keys(list).some((k) => k === file || (k.startsWith(`${file}: `) && el.text.includes(k.slice(file.length + 2))));
  for (const el of elements(src)) {
    const say = (what: string) => bad.push(`${file}:${el.line} ${what}`);
    const inside = (...tags: string[]) => el.up.find((u) => tags.includes(u.tag));
    if (el.tag === "form") say("<form>: use Form from ui.tsx");
    if (["input", "textarea", "select"].includes(el.tag)) {
      for (const a of ["pattern", "minLength"]) if (el.attrs.has(a)) say(`${a}: the message comes from the browser, in its own language; use err of Field`);
      const field = inside("Field");
      const type = el.attrs.get("type") ?? "text";
      if (field && canFail(field)) {
        const [, dd, wrong] = el.params;
        if (el.attrs.get("aria-describedby") !== dd || !dd) say("aria-describedby is not the line of its Field");
        if (el.attrs.get("aria-invalid") !== wrong || !wrong) say("aria-invalid is not the third value of its Field");
      } else if (el.attrs.has("aria-invalid") && !known(NOT_A_FIELD, el)) say("aria-invalid outside a Field that can be wrong");
      if (el.attrs.has("required") && !(field && canFail(field)) && !known(NOT_A_FIELD, el)) say("required without need on its Field");
      if (el.tag !== "select" && !CHOICE.test(type)) {
        if (!field && !known(NOT_A_FIELD, el)) say("a text field without Field");
        if (field && !canFail(field) && !known(ANY_TEXT, el)) say("a Field that cannot say what is wrong: give it need, err or reply, or list it in ANY_TEXT");
      }
    }
    if (el.tag === "button" && /\bbtn-(primary|danger)(?![\w-])/.test(el.attrs.get("className") ?? "") && !atWork(el.attrs.get("disabled") ?? "busy") && !el.attrs.has("aria-describedby") && !known(SAYS_WHY, el)) say(`disabled={${el.attrs.get("disabled")}}: use Send in FormEnd, which says why`);
    if (el.tag === "Send" && !inside("FormEnd", "Form", "FieldGroup")) say("Send outside FormEnd, Form and FieldGroup");
    if (el.tag === "Send" && el.attrs.get("tone") !== "plain" && inside("tr", "td", "li")) say("a main button in the rows of a table or a list");
  }
  return bad;
}

describe("fields guard", () => {
  it("every form says what is wrong in the same way", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(150);
    expect(Object.entries(sources).flatMap(([f, s]) => problems(f, s))).toEqual([]);
  });

  const field = (attrs: string, control: string) => `const a = <Form onSubmit={f}><Field label="Nama" ${attrs}>{(id, dd, bad) => ${control}}</Field><FormEnd><Send busy={busy}>Simpan</Send></FormEnd></Form>;`;
  const input = (attrs: string) => `<input id={id} aria-describedby={dd} aria-invalid={bad} ${attrs} />`;
  it.each([
    ["nothing to say", field("need={!v} err={e}", input("required")), null],
    ["a raw form", "const a = <form onSubmit={f} />;", /use Form/],
    ["a message of the browser", field("need={!v}", input('pattern="[a-z]+"')), /pattern/],
    ["a red border without a reason", "const a = <input aria-invalid={x} aria-label=\"Nama\" type=\"date\" />;", /outside a Field/],
    ["a reason without a red border", field("err={e}", "<input id={id} aria-describedby={dd} />"), /aria-invalid is not/],
    ["a reason that is not tied to the field", field("err={e}", '<input id={id} aria-describedby="lain" aria-invalid={bad} />'), /aria-describedby is not/],
    ["required, but only the browser knows", field("", "<select id={id} required />"), /required without need/],
    ["a field that cannot say what is wrong", field('hint="x"', "<input id={id} aria-describedby={dd} />"), /cannot say/],
    ["a field without Field", "const a = <textarea value={v} />;", /without Field/],
    ["a disabled button without a reason", 'const a = <button className="btn btn-primary" disabled={busy || !name}>Simpan</button>;', /says why/],
    ["a button that is at work", 'const a = <button className="btn btn-primary" disabled={!!busy || running.has(x.id)}>Simpan</button>;', null],
    ["Send with nothing to explain it", "const a = <Send busy={busy}>Simpan</Send>;", /Send outside/],
    ["a main button in a row", "const a = <li><FormEnd><Send>Simpan</Send></FormEnd></li>;", /rows/],
  ] as const)("%s", (_, src, want) => {
    const got = problems("x.tsx", src);
    if (want) expect(got.join("\n")).toMatch(want);
    else expect(got).toEqual([]);
  });

  it("the exceptions are still needed", () => {
    for (const k of [NOT_A_FIELD, ANY_TEXT, SAYS_WHY].flatMap((l) => Object.keys(l))) {
      const [file, part] = k.split(": ");
      expect([k, sources[file]?.includes(part ?? "")]).toEqual([k, true]);
    }
  });
});
