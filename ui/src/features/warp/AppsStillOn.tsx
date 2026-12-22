import { get, post } from "../../api";
import { useT } from "../../i18n";
import { Alert, usePoll } from "../../ui";
import type { AppProxy } from "./model";
import { appsStillOn } from "./proxyModel";
import { useAct } from "./useAct";

/** Sakelar proxy per aplikasi Docker sudah tidak ada di panel. Yang terlanjur menyala tetap harus bisa dimatikan dari sini. */
export default function AppsStillOn() {
  const t = useT();
  const q = usePoll(() => get<{ apps: AppProxy[] }>("/api/warp/apps?probe=0"), 60000);
  const { busy, note, act } = useAct(q.reload);
  const apps = appsStillOn(q.data?.apps);
  if (!apps.length && !note) return null;
  return (
    <div className="stack">
      {note && <Alert tone={note.tone}>{note.text}</Alert>}
      {apps.map((a) => (
        <div key={a.id} className="alert alert-warn px-app" role="status">
          <span>{t("proxy.apps.on", { name: a.name })}</span>
          <button type="button" className="btn btn-sm" disabled={!!busy} aria-label={t("proxy.apps.offAria", { name: a.name })} onClick={() => void act(a.id, () => post("/api/warp/apps", { id: a.id, enabled: false }), t("proxy.apps.done", { name: a.name }))}>
            {busy === a.id ? t("common.processing") : t("proxy.apps.off")}
          </button>
        </div>
      ))}
    </div>
  );
}
