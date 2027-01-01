import { useT } from "../../i18n";
import { Modal } from "../../ui";
import { net64 } from "./model";

/** An address that others know as bad, but that the owner knows. For IPv6 its /64, like the automatic blocking: a device changes its address inside it. */
export function AllowDialog({ ip, onGo, onClose }: { ip: string; onGo: (what: string) => void; onClose: () => void }) {
  const t = useT();
  const what = net64(ip) || ip;
  return (
    <Modal title={t("lists.allow.t", { ip: what })} onClose={onClose}>
      <div className="stack">
        <p>{t("lists.allow.d")}</p>
        <div className="row-end">
          <button data-read type="button" className="btn" data-autofocus onClick={onClose}>{t("common.cancel")}</button>
          <button type="button" className="btn btn-primary" onClick={() => onGo(what)}>{t("waf.allow")}</button>
        </div>
      </div>
    </Modal>
  );
}
