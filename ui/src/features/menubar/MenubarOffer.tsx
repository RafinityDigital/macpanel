import { useState } from "react";
import { Download, PanelTop, X } from "lucide-react";
import { errText, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card } from "../../ui";
import { useBusy, useJobActive } from "../manage/busy";
import { APP, installMenubar, useMenubar } from "./model";

/** Offers the menu bar app once, on the Overview, to whoever had MacPanel before it existed. Closed = never again, for every account. */
export default function MenubarOffer() {
  return getRole() === "admin" ? <Inner /> : null;
}

function Inner() {
  const t = useT();
  const { data, reload } = useMenubar();
  const busy = useBusy();
  const jobActive = useJobActive();
  const [err, setErr] = useState("");
  if (!data?.offer) return null;
  const act = (what: () => Promise<unknown>) => busy.run(APP, async () => {
    setErr("");
    try {
      await what();
    } catch (x) {
      setErr(errText(x));
    }
  });
  const close = () => act(async () => {
    await post("/api/menubar/offer", {});
    document.getElementById("main")?.focus({ preventScroll: true }); // the button goes away too; without this the focus falls back to <body>
    await reload();
  });
  return (
    <Card
      title={t("menubar.offer.title")}
      icon={PanelTop}
      action={
        <button type="button" className="btn btn-ghost btn-icon" aria-label={t("menubar.offer.close")} title={t("menubar.offer.close")} disabled={busy.has(APP)} onClick={() => void close()}>
          <X size={18} aria-hidden="true" />
        </button>
      }
    >
      <p>{t("menubar.desc")}{!data.here && <> {t("menubar.away")}</>}</p>
      {err && <Alert>{err}</Alert>}
      <div className="row">
        <button className="btn" disabled={busy.has(APP) || jobActive(t("apps.job.install", { name: t("menubar.name") }))} onClick={() => void act(() => installMenubar(() => void reload()))}>
          <Download size={16} aria-hidden="true" /> {t("apps.install")}
        </button>
      </div>
    </Card>
  );
}
