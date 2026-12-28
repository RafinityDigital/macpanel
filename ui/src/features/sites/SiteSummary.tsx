import { get } from "../../api";
import { Card, Chip, State, useLoad } from "../../ui";
import { useT } from "../../i18n";
import { MODE_LABEL, cert, health, healthHelp, type Site } from "./types";

/** Summary of one site in the General tab: real status, type, PHP, source, certificate. Also for sites with a custom config, which have no form.
 *  `saved` changes when the form below it was saved, so that it is read again. */
export function SiteSummary({ name, saved = 0 }: { name: string; saved?: number }) {
  const t = useT();
  const q = useLoad(() => get<{ sites: Site[] }>("/api/sites"), [name, saved]);
  const s = q.data?.sites.find((x) => x.name === name);
  if (!q.data)
    return (
      <Card title={t("dev.sd.summary")}>
        <State loading={q.loading} error={q.error} onRetry={q.reload}>{null}</State>
      </Card>
    );
  if (!s) return null;
  const h = health(s);
  const help = healthHelp(s);
  const source = s.mode === "proxy" ? `127.0.0.1:${s.target}` : s.target || "-";
  return (
    <Card title={t("dev.sd.summary")}>
      <dl className="kv">
        <div><dt>{t("apps.col.status")}</dt><dd className="row"><Chip tone={h.tone}>{h.text}</Chip>{s.enabled && s.maint && <Chip tone="warn">{t("dev.site.maint")}</Chip>}</dd></div>
        <div><dt>{t("dev.sl.col.kind")}</dt><dd>{MODE_LABEL[s.mode] ?? s.mode}</dd></div>
        {s.php && <div><dt>PHP</dt><dd className="mono">{s.php}</dd></div>}
        <div><dt>{t(s.mode === "proxy" ? "dev.sd.sum.upstream" : "dev.sd.sum.folder")}</dt><dd className="mono wrap-any">{source}</dd></div>
        <div>
          <dt>{t("dev.sl.col.cert")}</dt>
          <dd>{s.ssl_days == null ? <span className="muted">-</span> : <Chip tone={cert(s.ssl_days).tone}>{cert(s.ssl_days).text}</Chip>}</dd>
        </div>
      </dl>
      {help && <p className="small site-help">{help.text}{help.href && <> <a href={help.href}>{help.link}</a></>}</p>}
    </Card>
  );
}
