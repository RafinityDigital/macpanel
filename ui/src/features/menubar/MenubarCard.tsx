import { useState } from "react";
import { Download, PanelTop, Trash2 } from "lucide-react";
import { errText, getRole, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { Alert, Card, Chip, ConfirmDialog } from "../../ui";
import { useBusy, useJobActive } from "../manage/busy";
import { APP, installMenubar, TONE, useMenubar } from "./model";

/** The menu bar app on the Apps page. Only for admins: the server refuses the others. */
export default function MenubarCard() {
  return getRole() === "admin" ? <Inner /> : null;
}

function Inner() {
  const t = useT();
  const { data, reload } = useMenubar();
  const busy = useBusy();
  const jobActive = useJobActive();
  const [err, setErr] = useState("");
  const [ask, setAsk] = useState(false);
  if (!data) return null; // a panel that cannot tell has nothing to offer here; the rest of the page says when it is out of reach
  const name = t("menubar.name");
  const done = () => void reload();
  const install = () => busy.run(APP, async () => {
    setErr("");
    try {
      await installMenubar(done);
    } catch (x) {
      setErr(errText(x));
    }
  });
  const here = data.state === "on" || data.state === "off";
  const hint = data.state === "off" ? t("menubar.off") : data.state === "foreign" ? t("menubar.foreign") : "";
  return (
    <Card title={name} icon={PanelTop} action={<Chip tone={TONE[data.state]}>{t(`menubar.st.${data.state}`)}</Chip>}>
      <div id={`app-${APP}`} tabIndex={-1} className="stack">
        <p>{t("menubar.desc")}</p>
        {!data.here && <p className="small muted">{t("menubar.away")}</p>}
        {hint && <p className="small muted">{hint}</p>}
        {err && <Alert>{err}</Alert>}
        <div className="row">
          {data.state === "none" && (
            <button className="btn btn-sm" disabled={busy.has(APP) || jobActive(t("apps.job.install", { name }))} onClick={() => void install()}>
              <Download size={16} aria-hidden="true" /> {t("apps.install")}<span className="sr"> {name}</span>
            </button>
          )}
          {here && (
            <button className="btn btn-sm btn-danger-ghost" disabled={jobActive(t("apps.job.remove", { name }))} onClick={() => setAsk(true)}>
              <Trash2 size={16} aria-hidden="true" /> {t("apps.remove")}<span className="sr"> {name}</span>
            </button>
          )}
          {here && data.version && <span className="small muted mono">{data.version}</span>}
        </div>
      </div>
      {ask && (
        <ConfirmDialog
          title={t("apps.confirm.remove", { name })}
          word={APP}
          verb={t("apps.confirm.removeVerb")}
          body={<p>{t("menubar.removeBody")} {t("common.reauth")}</p>}
          onConfirm={async () => {
            const r = await post<{ job: number }>(`/api/apps/${APP}/remove`, { confirm: APP });
            trackJob(r.job, t("apps.job.remove", { name }), done);
          }}
          onClose={() => setAsk(false)}
        />
      )}
    </Card>
  );
}
