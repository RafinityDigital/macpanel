import { useEffect, useRef, useState } from "react";
import { ScrollText } from "lucide-react";
import { get } from "../../api";
import { Card, State, useLoad } from "../../ui";
import { useT } from "../../i18n";

export function Logs({ name }: { name: string }) {
  const t = useT();
  const [kind, setKind] = useState("access");
  const q = useLoad(() => get<{ lines: string[] }>(`/api/sites/${name}/logs?kind=${kind}&n=100`).then((r) => ({ kind, lines: r.lines })), [name, kind]);
  const { error, loading, reload } = q;
  // Selama jenis lain dimuat (atau jawabannya datang terlambat), baris log lama tidak boleh tampil di bawah nama jenis yang baru.
  const data = q.data?.kind === kind ? q.data : null;
  // Baris terbaru ada di bawah; itulah yang dicari saat membuka log.
  const box = useRef<HTMLPreElement>(null);
  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [data]);
  return (
    <Card
      title={t("apps.log")}
      action={
        <div className="row">
          <select aria-label={t("dev.log.kind")} value={kind} onChange={(e) => setKind(e.target.value)} style={{ width: "auto" }}>
            <option value="access">{t("dev.log.access")}</option>
            <option value="error">{t("dev.log.error")}</option>
          </select>
          <button className="btn" onClick={reload} disabled={loading}>{t("common.reload")}</button>
        </div>
      }
    >
      <State loading={!data} error={error} stale={!!data} empty={!!data && data.lines.length === 0} emptyState={kind === "access" ? { kind: "start", compact: true, icon: ScrollText, title: t("empty.slog.access.t"), desc: t("empty.slog.access.d") } : { kind: "ok", compact: true, title: t("dev.log.noError") }} onRetry={reload}>
        <pre ref={box} className="logbox mono" tabIndex={0} aria-label={t(kind === "access" ? "dev.log.access" : "dev.log.error")}>{data?.lines.join("\n")}</pre>
      </State>
    </Card>
  );
}
