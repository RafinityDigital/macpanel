import { useState } from "react";
import { FolderSymlink, ScrollText } from "lucide-react";
import { get } from "../../api";
import { Card, type EmptyProps } from "../../ui";
import { useT } from "../../i18n";
import { LogView } from "../logs/LogView";
import type { LogData } from "../logs/model";

// Icons: ScrollText = a log with nothing in it yet, FolderSymlink = a log folder that points out of the project.

type Kind = "access" | "error" | "app" | "php";
interface KindInfo { id: Kind; php?: string; outside?: boolean }

/** Always there. The server offers the app and PHP logs only when this site has them, and only to admins. */
const NGINX: KindInfo[] = [{ id: "access" }, { id: "error" }];

export function Logs({ name }: { name: string }) {
  const t = useT();
  const [kind, setKind] = useState<Kind>("access");
  const [kinds, setKinds] = useState(NGINX);
  const php = kinds.find((k) => k.id === "php")?.php ?? "";
  const label = (k: Kind) => t(`dev.log.${k}`, { v: php });
  const load = async (n: number): Promise<LogData> => {
    const r = await get<LogData & { kinds?: KindInfo[] }>(`/api/sites/${name}/logs?kind=${kind}&n=${n}`);
    if (r.kinds) setKinds(r.kinds);
    return r;
  };
  const deep = kinds.length > NGINX.length;
  const empty: Record<Kind, EmptyProps> = {
    access: { kind: "start", compact: true, icon: ScrollText, title: t("empty.slog.access.t"), desc: t(name === "panel" ? "empty.slog.panel.d" : "empty.slog.access.d") },
    error: { kind: "ok", compact: true, title: t("dev.log.noError"), desc: deep ? t("dev.log.noErrorApp") : undefined },
    app: kinds.some((k) => k.id === "app" && k.outside)
      ? { kind: "off", compact: true, icon: FolderSymlink, title: t("dev.log.outside.t"), desc: t("dev.log.outside.d") }
      : { kind: "start", compact: true, icon: ScrollText, title: t("empty.slog.app.t"), desc: t("empty.slog.app.d") },
    php: { kind: "ok", compact: true, title: t("dev.log.noPhp") },
  };
  return (
    <Card
      title={t("apps.log")}
      action={
        <select data-read className="logv-kind" aria-label={t("dev.log.kind")} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
          {kinds.map((k) => <option key={k.id} value={k.id}>{label(k.id)}</option>)}
        </select>
      }
    >
      <div className="stack">
        {kind === "php" && <p className="small muted">{t("dev.log.phpNote", { v: php })}</p>}
        <LogView key={`${name} ${kind}`} load={load} label={label(kind)} file={`${name}-${kind}`} empty={empty[kind]} />
      </div>
    </Card>
  );
}
