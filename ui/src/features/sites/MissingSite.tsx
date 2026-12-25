import { useState, type ReactNode } from "react";
import { Globe, Play } from "lucide-react";
import { errText, get, post } from "../../api";
import { Alert, Card, EmptyState, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { useExpire } from "../ui/useExpire";
import type { Site } from "./types";

/**
 * A site without an active config: paused, or really not there. The server answers both with the same 404, so the difference is read from the list of sites.
 * `children` (the delete card) only shows for a paused site: without it a paused site could not be deleted from the panel.
 */
export function MissingSite({ name, host, onResumed, children }: { name: string; host: string; onResumed: () => Promise<void>; children: ReactNode }) {
  const t = useT();
  const q = useLoad(() => get<{ sites: Site[] }>("/api/sites"), [name]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useExpire(err, () => setErr(""));
  const paused = q.data?.sites?.some((s) => s.name === name && !s.enabled);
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
    <State loading={q.loading && !q.data} error={q.error} stale={!!q.data} onRetry={q.reload}>
      {paused ? (
        <>
          <Card title={t("dev.sd.pausedTitle")}>
            <p className="muted small">{t("dev.sd.pausedBody", { host })}</p>
            {err && <Alert>{err}</Alert>}
            <div>
              <button className="btn btn-primary" aria-disabled={busy} onClick={() => void resume()}>
                <Play size={18} aria-hidden="true" />
                {t("dev.sl.resume")}
              </button>
            </div>
          </Card>
          {children}
        </>
      ) : (
        <Card>
          <EmptyState kind="off" icon={Globe} title={t("dev.sd.goneTitle", { host })} desc={t("dev.sd.goneBody")} action={{ label: t("dev.sd.allSites"), href: "#/website" }} />
        </Card>
      )}
    </State>
  );
}
