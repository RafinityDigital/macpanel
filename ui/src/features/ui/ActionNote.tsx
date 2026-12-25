import { useEffect, useRef } from "react";
import { Alert } from "../../ui";

/** Result of one action in a long card. Sticks below the top bar while the card is visible, because the button can be far down: on a phone, a message at the
 *  start of the Connections card is more than one screen above the pressed button, and disappears before it can be seen.
 *  `focus`: the pressed button disappears too (its row is removed, its state changes), so the focus moves to this message instead of falling to <body>.
 *  Every new result moves it again, also while the previous message still shows; that is why `note` must be an object from state, not created on render. */
export function ActionNote({ note, focus = false }: { note: { tone: "ok" | "bad" | "warn"; text: string } | null; focus?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (focus) box.current?.focus({ preventScroll: true }); }, [note, focus]);
  return note ? <div className="act-note" ref={box} tabIndex={focus ? -1 : undefined}><Alert tone={note.tone}>{note.text}</Alert></div> : null;
}
