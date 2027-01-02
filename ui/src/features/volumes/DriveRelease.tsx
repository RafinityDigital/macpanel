import { useEffect, useState } from "react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { errMsg } from "../../serverText";
import { Alert, Field, FieldGroup, FormEnd, Modal, Send, typedAgain } from "../../ui";
import { checkDrive, procNames, type Drive, type DriveCheck, type DriveVol } from "./drives";

type Mode = "unmount" | "eject";

/**
 * Unmount dialog: choose unmount only (the disk stays plugged in) or eject (the physical disk is powered down and gone until it is plugged in again).
 * The use of the disk is checked first and shown; a running Docker/backup cannot be forced, open files can by typing "force".
 * The CLI repeats the same check right before diskutil, so this dialog is not the only guard.
 */
export default function DriveRelease({ vol, drive, onClose, onDone }: { vol: DriveVol; drive: Drive; onClose: () => void; onDone: (ok: boolean, msg: string) => void }) {
  const t = useT();
  const [mode, setMode] = useState<Mode>(drive.image ? "eject" : "unmount");
  const [chk, setChk] = useState<DriveCheck | null>(null);
  const [chkErr, setChkErr] = useState("");
  const [force, setForce] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const others = drive.volumes.filter((v) => v.id !== vol.id && v.mounted);

  useEffect(() => {
    let live = true;
    setChk(null);
    setChkErr("");
    setForce(false);
    setTyped("");
    checkDrive(vol.id, mode === "eject").then(
      (c) => live && setChk(c),
      (e) => live && setChkErr(errText(e)),
    );
    return () => {
      live = false;
    };
  }, [vol.id, mode]);

  const word = t("drive.forceWord"); // what is typed follows the UI language; the server always receives "paksa"
  const blocked = !!chk && chk.block.length > 0;
  const needForce = !!chk && !blocked && chk.busy.length > 0;
  const verb = mode === "eject" ? t("drive.eject") : t("drive.unmount");

  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ job: number }>("/api/sys/drive", { action: mode, id: vol.id, force: needForce && force, confirm: needForce && force ? "paksa" : "" });
      const label = t(mode === "eject" ? "drive.job.eject" : "drive.job.unmount", { name: mode === "eject" && !drive.image ? drive.name : vol.name });
      trackJob(r.job, label, (j) => onDone(j.status === "ok", t(j.status === "ok" ? (drive.image ? "drive.done.image" : mode === "eject" ? "drive.done.eject" : "drive.done.unmount") : "drive.fail", { name: vol.name })));
      onClose();
    } catch (e) {
      setErr(errText(e));
      setBusy(false);
    }
  };

  const pn = chk ? procNames(chk.busy) : { names: [], more: 0 };
  return (
    <Modal title={t(drive.image ? "drive.ejectOf" : "drive.title", { name: vol.name })} onClose={onClose}>
      <FieldGroup>
      <div className="stack">
        {drive.image ? <p>{t("drive.imageHelp")}</p> : <fieldset className="loc-pick drive-pick" disabled={busy}>
          <legend className="small">{t("drive.how")}</legend>
          {(["unmount", "eject"] as const).map((m) => (
            <label key={m} className={`loc-opt${mode === m ? " on" : ""}`}>
              <input type="radio" name={`drive-mode-${vol.id}`} value={m} checked={mode === m} onChange={() => setMode(m)} />
              <span className="loc-txt">
                <b>{m === "eject" ? t("drive.eject") : t("drive.unmount")}</b>
                <span className="small muted">{m === "eject" ? t("drive.ejectHelp", { disk: drive.name, size: fmtBytes(drive.size) }) : t("drive.unmountHelp")}</span>
              </span>
            </label>
          ))}
        </fieldset>}
        {mode === "eject" && others.length > 0 && <Alert tone="warn">{t("drive.ejectOthers", { list: others.map((v) => v.name).join(", ") })}</Alert>}

        <div aria-live="polite" className="stack">
          {!chk && !chkErr && <p className="small muted">{t("drive.checking")}</p>}
          {chkErr && <Alert tone="bad">{chkErr}</Alert>}
          {chk?.block.map((b) => (
            <Alert key={b} tone="bad">
              {errMsg(b)}
            </Alert>
          ))}
          {needForce && (
            <Alert tone="warn">
              {t("drive.busy", { list: pn.names.join(", ") + (pn.more ? t("drive.busyMore", { n: pn.more }) : "") })}
            </Alert>
          )}
          {chk?.warn.map((w) => (
            <p key={w} className="small muted">
              {errMsg(w)}
            </p>
          ))}
          {chk && chk.ok && <p className="small">{t("drive.free")}</p>}
        </div>

        {needForce && (
          <>
            <label className="check">
              <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
              <span>{t("drive.force")}</span>
            </label>
            {force && (
              <Field label={t("drive.forceType", { word })} hint={t("drive.forceHint")} {...typedAgain(typed, word)}>
                {(id, d, bad) => <input id={id} aria-describedby={d} aria-invalid={bad} className="mono" placeholder={word} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false} />}
              </Field>
            )}
          </>
        )}
        {err && <Alert tone="bad">{err}</Alert>}
        <FormEnd lacks={[needForce && !force && t("form.ack")]} why={blocked || chkErr ? t("form.above") : !chk && t("drive.checking")} ready={t("src.lv.can")}>
          <button className="btn" onClick={onClose}>{t("common.cancel")}</button>
          <Send tone="danger" busy={busy} onClick={submit}>{busy ? t("common.processing") : verb}</Send>
        </FormEnd>
      </div>
      </FieldGroup>
    </Modal>
  );
}
