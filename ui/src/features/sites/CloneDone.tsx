import { useEffect, useMemo, useRef } from "react";
import { useT } from "../../i18n";
import { Alert, Modal, sentence } from "../../ui";
import { cloneReport, type FileKeys } from "./cloneReport";
import { Names } from "./EnvKeysCard";

/** The result of a clone stays open until it is read: some keys may still work in the copy, and only the owner knows what they are for. */
export function CloneDone({ name, output, onClose, onOpen }: { name: string; output: string; onClose: () => void; onOpen: () => void }) {
  const t = useT();
  const r = useMemo(() => cloneReport(output), [output]);
  const open = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // The button that was pressed is gone, and the focus with it. Without scrolling: on a phone what has to be checked is above, out of sight of this button.
    open.current?.focus({ preventScroll: true });
  }, []);
  const check = r.unknown.length + r.warnings.length > 0;
  const env = r.emptied.length + r.muted.length + r.unknown.length > 0;
  return (
    <Modal title={t("clone.done", { name })} onClose={onClose}>
      <div className="stack">
        {r.note && <p className="small muted wrap-any">{r.note}</p>}
        {check && (
          <section className="stack" aria-labelledby="clone-check">
            <h3 id="clone-check" className="h3">{t("clone.check")}</h3>
            {r.warnings.map((w) => <Alert key={w} tone="warn">{sentence(w)}</Alert>)}
            {r.wordpress && <p className="small"><a href="#/dokumen/02-website.md">{t("clone.guide")}</a></p>}
            {r.unknown.map((f) => <Keys key={f.file} text="clone.unknown" f={f} />)}
          </section>
        )}
        <section className="stack" aria-labelledby="clone-off">
          <h3 id="clone-off" className="h3">{t("clone.off")}</h3>
          {r.emptied.map((f) => <Keys key={f.file} text="clone.emptied" f={f} />)}
          {r.muted.map((f) => <Keys key={f.file} text="clone.muted" f={f} />)}
          {r.events.length > 0 && <Keys text="clone.events" f={{ file: "", keys: r.events }} />}
          {r.emptied.length === 0 && <p className="small muted">{t("clone.nothing")}</p>}
        </section>
        <div className="row-end">
          {env && <a className="btn" href={`#/website/${name}/env`}>{t("clone.env")}</a>}
          <button ref={open} type="button" className="btn btn-primary" onClick={onOpen}>{t("clone.open")}</button>
        </div>
      </div>
    </Modal>
  );
}

function Keys({ text, f }: { text: string; f: FileKeys }) {
  const t = useT();
  return (
    <div className="stack">
      <p className="small wrap-any">{t(text, { file: f.file })}</p>
      <Names names={f.keys} />
    </div>
  );
}
