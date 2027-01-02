// What every form of the panel shares: how a field says what is wrong, why the main button is disabled, and where the focus goes. The rules for people are in
// docs/DESIGN.md, section "Formulir"; fields.guard.test.ts keeps the pages to them.
import { createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useMemo, useState, type ComponentProps, type FormEvent, type KeyboardEvent, type ReactNode } from "react";
import { errText } from "../../api";
import { t as tr, useT } from "../../i18n";
import { sentence } from "../../lib";
import { refusalIn } from "../../serverText";

/** Fields say here what they still need. `tried`: the form was sent while something was missing, so nothing is kept back any more. */
const Group = createContext<{ put: (id: string, lack: string) => void; tried: boolean } | null>(null);
const Lacks = createContext<{ all: string[]; /** the first field with something to fill in or to correct */ first: string }>({ all: [], first: "" });
/** The reason next to the button: its id, and whether the button is disabled by it. */
const End = createContext<{ id: string; off: boolean } | null>(null);

const order = (a: string, b: string) => {
  const [x, y] = [document.getElementById(a), document.getElementById(b)];
  return x && y && x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_PRECEDING ? 1 : -1;
};

function useGroup() {
  const [open, setOpen] = useState<ReadonlyMap<string, string>>(new Map());
  const [tried, setTried] = useState(false);
  const put = useCallback((id: string, lack: string) => setOpen((was) => {
    if ((was.get(id) ?? "") === lack) return was;
    const now = new Map(was);
    if (lack) now.set(id, lack);
    else now.delete(id);
    return now;
  }), []);
  const lacks = useMemo(() => {
    const ids = [...open.keys()].sort(order);
    return { all: ids.map((id) => open.get(id)!), first: ids[0] ?? "" };
  }, [open]);
  return {
    group: useMemo(() => ({ put, tried }), [put, tried]),
    lacks,
    toFirst: () => {
      setTried(true);
      document.getElementById(lacks.first)?.focus();
    },
  };
}

/** Fields and their button where there is no <form>: a dialog in which Enter must not start anything. */
export function FieldGroup({ children }: { children: ReactNode }) {
  const { group, lacks } = useGroup();
  return <Group.Provider value={group}><Lacks.Provider value={lacks}>{children}</Lacks.Provider></Group.Provider>;
}

/** A form that checks its fields itself: the messages of the browser come in the language of the browser. Sent while something is missing, also with Enter while the button is disabled, the focus goes to the first field that needs something. */
export function Form({ onSubmit, children, ...rest }: Omit<ComponentProps<"form">, "onSubmit"> & { onSubmit: (e: FormEvent<HTMLFormElement>) => unknown }) {
  const { group, lacks, toFirst } = useGroup();
  const onKey = (e: KeyboardEvent<HTMLFormElement>) => {
    const el = e.target as HTMLInputElement;
    if (e.key !== "Enter" || e.defaultPrevented || e.nativeEvent.isComposing || el.tagName !== "INPUT" || /^(checkbox|radio|file|color)$/.test(el.type) || !lacks.all.length) return;
    e.preventDefault();
    toFirst();
  };
  return (
    <Group.Provider value={group}>
      <Lacks.Provider value={lacks}>
        <form {...rest} noValidate onKeyDown={onKey} onSubmit={(e) => { e.preventDefault(); if (lacks.all.length) toFirst(); else void onSubmit(e); }}>{children}</form>
      </Lacks.Provider>
    </Group.Provider>
  );
}

/** A label inside a sentence: "Port (opsional)" -> "port". Names and abbreviations keep their capital. */
const inSentence = (label: ReactNode) => {
  const s = typeof label === "string" ? label.replace(/\s*\([^()]*\)$/, "") : "";
  return /^[A-Z][a-z]/.test(s) && !/^(Mac|Git|Docker|Telegram|Redis|Node|Cloudflare)\b/.test(s) ? s[0].toLowerCase() + s.slice(1) : s;
};

export interface FieldProps {
  label: ReactNode;
  hint?: string;
  /** Has to be filled in and is still empty: the hint starts with "Required.", without red. */
  need?: boolean;
  /** What is wrong with the value: red, in the place of the hint. The button is disabled until it is right. */
  err?: string;
  /** The value may still become right by typing on, so `err` waits until the field is left or the form is sent. */
  late?: boolean;
  /** What the server answered about this value: looks like `err` and takes the focus, but the button stays usable, because the same value may be right by now. */
  reply?: string;
  /** How the reason next to the button names what is missing, when the label does not fit there. */
  lack?: string;
  /** Another text that this line can show and that needs more lines than the hint: its height is kept as well. */
  room?: string;
  /** The label is for screen readers only: the title of the card already says what the field holds. */
  titled?: boolean;
  /** `bad` belongs in aria-invalid, which draws the red border. */
  children: (id: string, describedBy: string | undefined, bad: boolean) => ReactNode;
}

/** Label, field, and one line below it. A field that can be wrong keeps the room of that line, so that nothing moves when the text changes. */
export function Field({ label, hint, need, err, late = false, reply, lack, room, titled = false, children }: FieldProps) {
  const t = useT();
  const id = useId();
  const put = useContext(Group)?.put;
  const tried = useContext(Group)?.tried;
  const [left, setLeft] = useState(false);
  /** The answer that was there when the value was changed: it says nothing about the new value. */
  const [past, setPast] = useState("");
  const name = inSentence(lack ?? label);
  const open = need ? name : err ? (lack ? name : t("form.valid", { what: name })) : "";
  useLayoutEffect(() => {
    put?.(id, open);
    return () => put?.(id, "");
  }, [put, id, open]);
  useEffect(() => {
    if (reply) document.getElementById(id)?.focus();
    else setPast("");
  }, [reply, id]);
  const told = reply && reply !== past ? reply : "";
  const wrong = (err && !need && (!late || left || tried) ? err : "") || told;
  const canFail = need !== undefined || err !== undefined || reply !== undefined;
  const full = [need !== undefined && t("form.required"), hint].filter(Boolean).join(" ");
  const text = wrong || (need ? full : hint) || "";
  const hid = text ? `${id}-h` : undefined;
  return (
    <div className="field" onBlur={() => setLeft(true)} onChange={() => setPast(reply ?? "")}>
      <label htmlFor={id} className={titled ? "sr" : undefined}>{label}</label>
      {children(id, hid, !!wrong)}
      {(text || canFail) && (
        <p id={hid} className={`small ${wrong ? "field-err" : "muted"}${canFail ? " field-note" : ""}`} data-room={canFail ? full || "\u00a0" : undefined} data-more={room}>
          {canFail ? <span>{text}</span> : text}
        </p>
      )}
    </div>
  );
}

/** For a choice that is not one field, such as a row of day buttons: what is missing there. `id` is the element that gets the focus. */
export function useLack(id: string, lack: string) {
  const put = useContext(Group)?.put;
  useLayoutEffect(() => {
    put?.(id, lack);
    return () => put?.(id, "");
  }, [put, id, lack]);
}

/** The line that belongs to such a choice. Only its colour changes: a line that comes and goes would move the choice under the pointer. */
export const Need = ({ bad, children }: { bad: boolean; children: ReactNode }) => <p className={`small ${bad ? "field-err" : "muted"}`}>{children}</p>;

/** The end of a form: why the main button is disabled, then the buttons. `lacks`: what is missing outside the fields (nothing ticked). `why`: a whole sentence for any other reason (nothing was changed). `ready`: said when nothing is missing. */
export function FormEnd({ lacks = [], why = "", ready, alert, className = "form-end", children }: { lacks?: (string | false | undefined)[]; why?: string | false; ready?: string; alert?: ReactNode; className?: string; children: ReactNode }) {
  const t = useT();
  const id = useId();
  const all = [...useContext(Lacks).all, ...lacks.filter(Boolean)];
  const off = all.length > 0 || !!why;
  const end = useMemo(() => ({ id, off }), [id, off]);
  return (
    <div className={className}>
      {alert}
      <p id={id} className={`small${off ? "" : " muted"}`} role="status">{all.length ? t("form.lacks", { what: all.join(", ") }) : why || (ready ?? t("form.ready"))}</p>
      <div className="row-end"><End.Provider value={end}>{children}</End.Provider></div>
    </div>
  );
}

/** The main button of a form, inside FormEnd. In a form of one field with the button beside it, and where somebody signs in, the line below the field is the reason; `off`: disabled for another reason, which the element in aria-describedby says. `busy`: disabled because it is at work, which needs no reason. `tone`: plain where the form is not the main thing of its card. */
export function Send({ busy = false, off = false, tone = "primary", ...rest }: Omit<ComponentProps<"button">, "disabled" | "className"> & { busy?: boolean; off?: boolean; tone?: "primary" | "danger" | "plain" }) {
  const { all, first } = useContext(Lacks);
  const end = useContext(End) ?? { id: rest["aria-describedby"] ?? (first && `${first}-h`), off: off || all.length > 0 };
  return <button {...rest} className={tone === "plain" ? "btn" : `btn btn-${tone}`} aria-describedby={end.id || undefined} disabled={busy || end.off} />;
}

/** "" while the field is empty (that is `need`) or the value fits; otherwise the text. A string is a pattern for the whole value, like the HTML attribute. */
export const unless = (value: string, fits: RegExp | string | boolean, text: string) => (value === "" || (typeof fits === "boolean" ? fits : (typeof fits === "string" ? new RegExp(`^(?:${fits})$`) : fits).test(value)) ? "" : text);
/** For a field in which a word has to be typed again. A beginning of the word is not wrong, only not finished. */
export const typedAgain = (typed: string, word: string) => ({ need: typed === "", err: unless(typed, typed === word, tr("confirm.differs", { word })), late: word.startsWith(typed), lack: tr("confirm.lack", { word }) });
/** A whole number from `lo` to `hi`. */
export const inRange = (value: string, lo: number, hi: number) => unless(value, /^\d+$/.test(value) && Number(value) >= lo && Number(value) <= hi, tr("form.range", { lo, hi }));

/** The answer of the server to the last try, in two parts: what is about one field is shown there (`at`), everything else stays above the buttons (`rest`).
 *  `about`: per field the keys of the messages about it; only fields that are on the screen, or the message would be lost.
 *  `named`: messages that carry the name of the field themselves, in this argument. */
export function useReply<F extends string>(about: Partial<Record<F, readonly string[]>> = {}, named: Record<string, string> = {}) {
  const [said, setSaid] = useState<{ at: string; text: string }>({ at: "", text: "" });
  return {
    at: (f: F) => (said.at === f ? said.text : ""),
    rest: said.at ? "" : said.text,
    clear: () => setSaid({ at: "", text: "" }),
    /** A refusal that the page words itself. */
    say: (f: F, text: string) => setSaid({ at: f, text }),
    /** An error that was thrown, or the output of a job that failed together with what it says in short. True when it is about a field. */
    fail: (e: unknown, text = errText(e)) => {
      const r = refusalIn(e);
      const at = (r.key in named && r.args[named[r.key]]) || Object.keys(about).find((f) => about[f as F]!.includes(r.key));
      setSaid(at ? { at, text: sentence(r.text).replace(/([^.!?…])$/, "$1.") } : { at: "", text });
      return !!at;
    },
  };
}
