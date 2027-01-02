import { useState } from "react";
import { errText } from "../../api";
import { useNoteExpire } from "../ui/useExpire";

export type Note = { tone: "ok" | "bad"; text: string } | null;

/** One action at a time per card: the buttons are locked while it runs, then the data is reloaded and the result is shown. */
export function useAct(reload: () => Promise<unknown>) {
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState<Note>(null);
  useNoteExpire(note, () => setNote(null));
  /** true on success. Empty okText = no message (the result is already visible in the card); a function = the sentence depends on the result.
   *  `told`: true when a field of the form says what went wrong, so that the card does not say it a second time. */
  const act = async (key: string, run: () => Promise<unknown>, okText: string | (() => string) = "", told?: (e: unknown) => boolean): Promise<boolean> => {
    setBusy(key);
    setNote(null);
    try {
      await run();
      await reload();
      const text = typeof okText === "function" ? okText() : okText;
      if (text) setNote({ tone: "ok", text });
      return true;
    } catch (e) {
      if (!told?.(e)) setNote({ tone: "bad", text: errText(e) });
      void reload().catch(() => undefined); // even a failed action can change the state; the card must not show the old one
      return false;
    } finally {
      setBusy("");
    }
  };
  return { busy, note, setNote, act };
}
