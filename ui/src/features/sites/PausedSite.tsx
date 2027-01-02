import { useState } from "react";
import { Play } from "lucide-react";
import { errText, post } from "../../api";
import { can } from "../../role";
import { Alert, Card } from "../../ui";
import { useT } from "../../i18n";
import { useExpire } from "../ui/useExpire";

/** The first tab of a paused site: what still works, and the button that brings it back. */
export function PausedSite({ name, host, onResumed }: { name: string; host: string; onResumed: () => Promise<void> }) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const resume = async () => {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      await post(`/api/sites/${name}/enable`, {});
      await onResumed();
    } catch (x) {
      setErr(errText(x));
    }
    setBusy(false);
  };
  return (
    <Card title={t("dev.sd.pausedTitle")}>
      <p className="muted small">{t(can("config") ? "dev.sd.pausedBody" : "dev.sd.pausedAsk", { host })}</p>
      {err && <Alert>{err}</Alert>}
      {can("config") && (
        <div>
          <button className="btn btn-primary" aria-disabled={busy} onClick={() => void resume()}>
            <Play size={18} aria-hidden="true" />
            {t("dev.sl.resume")}
          </button>
        </div>
      )}
    </Card>
  );
}
