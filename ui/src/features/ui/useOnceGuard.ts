import { useState } from "react";

/** Guard for a dialog with a secret that is shown only once. A touch outside the dialog and Escape close it too, and on a phone that area is half the screen;
 *  so as long as the secret was not copied, the first attempt only warns and the second one closes it. */
export function useOnceGuard(onClose: () => void) {
  const [copied, setCopied] = useState(false);
  const [asked, setAsked] = useState(false);
  return {
    warn: asked && !copied,
    onCopied: () => setCopied(true),
    tryClose: () => (copied || asked ? onClose() : setAsked(true)),
  };
}
