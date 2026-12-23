import { get } from "../../api";
import { Card, Chip, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { MODE_LABEL, health, type Site } from "./types";

/** Ringkasan satu situs di tab Umum: status nyata, jenis, PHP, sumber, sertifikat. Berlaku juga untuk situs ber-config kustom yang tidak punya formulir. */
export function SiteSummary({ name }: { name: string }) {
  const t = useT();
  const q = useLoad(() => get<{ sites: Site[] }>("/api/sites"), [name]);
  const s = q.data?.sites.find((x) => x.name === name);
  if (!q.data)
    return (
      <Card title={t("dev.sd.summary")}>
        <State loading={q.loading} error={q.error} onRetry={q.reload}>{null}</State>
      </Card>
    );
  if (!s) return null;
  const h = health(s);
  const source = s.mode === "proxy" ? `127.0.0.1:${s.target}` : s.target || "-";
  return (
    <Card title={t("dev.sd.summary")}>
      <dl className="kv">
        <div><dt>{t("apps.col.status")}</dt><dd><Chip tone={h.tone}>{h.text}</Chip></dd></div>
        <div><dt>{t("dev.sl.col.kind")}</dt><dd>{MODE_LABEL[s.mode] ?? s.mode}</dd></div>
        {s.php && <div><dt>PHP</dt><dd className="mono">{s.php}</dd></div>}
        <div><dt>{t(s.mode === "proxy" ? "dev.sd.sum.upstream" : "dev.sd.sum.folder")}</dt><dd className="mono wrap-any">{source}</dd></div>
        <div>
          <dt>{t("dev.sl.col.cert")}</dt>
          <dd>{s.ssl_days == null ? <span className="muted">-</span> : <Chip tone={s.ssl_days < 0 ? "bad" : s.ssl_days < 30 ? "warn" : "ok"}>{s.ssl_days < 0 ? t("dev.ssl.expired") : t("fmt.day", { n: s.ssl_days })}</Chip>}</dd>
        </div>
      </dl>
    </Card>
  );
}
