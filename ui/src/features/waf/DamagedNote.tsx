import { useState } from "react";
import { useT } from "../../i18n";
import { Alert } from "../../ui";

const KEY = "panel-waf-damaged";

/** The settings file could not be read, so the list started empty. `path` is the copy; its name has the time in it, so the next time shows the note again after
 *  this one was closed. */
export function DamagedNote({ path }: { path: string }) {
  const t = useT();
  const [closed, setClosed] = useState(() => localStorage.getItem(KEY));
  const close = () => {
    localStorage.setItem(KEY, path);
    setClosed(path);
    document.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]')?.focus({ preventScroll: true }); // the button is gone
  };
  if (closed === path) return null;
  return (
    <Alert tone="warn">
      <span className="waf-late">
        <span className="wrap-any">{t("waf.damaged", { path })}</span>
        <button data-own type="button" className="btn btn-sm" onClick={close}>{t("common.close")}</button>
      </span>
    </Alert>
  );
}
