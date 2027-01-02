import { useLayoutEffect, useRef, useState } from "react";
import { useT } from "../../i18n";
import { holdPage } from "../../route";
import { Modal } from "../../ui";

/** Asks before unsaved input is lost, however the page is left: a link, the menu, the search, or the Back button of the browser. Put `dialog` on the page, and
 *  call `free` when what was filled in is saved or no longer matters. */
export function useLeave(dirty: boolean, text: string, onStay?: () => void) {
  const t = useT();
  const [leave, setLeave] = useState<(() => void) | null>(null);
  const free = useRef(() => {});
  useLayoutEffect(() => {
    if (!dirty) return;
    free.current = holdPage((go) => setLeave(() => go));
    return free.current;
  }, [dirty]);
  const stay = () => {
    setLeave(null);
    onStay?.();
  };
  const dialog = leave && (
    <Modal title={t("dev.sd.unsaved")} onClose={stay}>
      <div className="stack">
        <p>{text}</p>
        <div className="row-end">
          <button type="button" className="btn" data-autofocus onClick={stay}>{t("dev.sd.stay")}</button>
          <button type="button" className="btn btn-danger" onClick={() => { setLeave(null); leave(); }}>{t("dev.sd.discard")}</button>
        </div>
      </div>
    </Modal>
  );
  return { dialog, free: () => free.current() };
}
