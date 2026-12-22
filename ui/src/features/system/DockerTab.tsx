import { Container } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Card, EmptyState, State, sentence, useLoad } from "../../ui";

export default function DockerTab() {
  const t = useT();
  const q = useLoad(() => get<{ installed: boolean; running?: boolean; error?: string; containers?: { name: string; image: string; status: string; ports: string }[] }>("/api/sys/docker"));
  const d = q.data;
  const list = d?.containers ?? [];
  const action = { label: t("empty.sysdk.open"), href: "#/docker" };
  return (
    <Card title="Docker" icon={Container}>
      <State loading={q.loading && !q.data} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && !d.installed && <EmptyState kind="off" compact icon={Container} title={t("empty.sysdk.none.t")} desc={t("system.dk.none")} action={action} />}
        {d?.installed && !d.running && <EmptyState kind="off" compact icon={Container} title={t("system.dk.down")} desc={d.error ? sentence(d.error) : undefined} action={action} />}
        {d?.running && list.length === 0 && <EmptyState kind="start" compact icon={Container} title={t("system.dk.empty")} desc={t("empty.sysdk.empty.d")} action={action} />}
        {d?.running && list.length > 0 && (
          <ul className="list">{list.map((c) => <li key={c.name} className="list-row"><div><p className="mono">{c.name}</p><p className="small muted">{c.image} · {c.status}{c.ports ? ` · ${c.ports}` : ""}</p></div></li>)}</ul>
        )}
        <p className="small muted">{t("system.dk.ro")}</p>
      </State>
    </Card>
  );
}
