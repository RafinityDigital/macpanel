import { fmtTime } from "../../api";
import { useT } from "../../i18n";
import { Card } from "../../ui";

export interface MacosNews {
  version: string;
  updates: { name: string; version: string }[];
  checked: number;
}

/** Updates that macOS found by itself. The panel only tells: installing needs the Mac password and a restart, and is done in System Settings. */
export default function MacosCard({ data }: { data?: MacosNews | null }) {
  const t = useT();
  if (!data?.updates.length) return null;
  const [first, ...rest] = data.updates;
  return (
    <Card title={rest.length ? t("ops.mac.many", { n: data.updates.length }) : t("ops.mac.one", { name: first.name })}>
      <div className="stack-tight">
        {rest.length > 0 && <p>{data.updates.map((u) => u.name).join(", ")}</p>}
        <p>{t("ops.mac.how", { version: data.version })}</p>
        <p className="small muted">
          {t("ops.mac.restart")} {data.checked > 0 && t("ops.mac.checked", { time: fmtTime(data.checked) })}
        </p>
      </div>
    </Card>
  );
}
