import { Siren } from "lucide-react";
import { useT } from "../../i18n";
import { serverNow } from "../../jobs";
import { Alert, Chip, EmptyState } from "../../ui";

// Icon: Siren = emergency mode, as on the WAF page.

const USUAL = 15; // minutes until Cloudflare has announced a new address; often less

/** A temporary address that exists but that nobody can open yet. Not a link: opened too early, a browser goes on believing for a while that it does not exist. */
export function TempWait({ url, since, forever }: { url: string; since: number; forever: boolean }) {
  const t = useT();
  const min = since ? Math.max(0, Math.floor((serverNow() - since) / 60)) : 0;
  return (
    <>
      <dl className="kv pub-kv">
        <div><dt>{t("pub.address")}</dt><dd className="mono wrap-any">{url}</dd></div>
        <div>
          <dt>{t("guard.wait.state")}</dt>
          <dd className="row" role="status"><Chip tone="warn" busy>{t("guard.wait.chip")}</Chip>{min > 0 && <span>{t("guard.wait.since", { n: min })}</span>}</dd>
        </div>
        <div><dt>{t("pub.row.limit")}</dt><dd>{t(forever ? "pub.forever" : "guard.wait.limit")}</dd></div>
      </dl>
      <div className="stack-tight">
        <p>{t(min >= USUAL ? "guard.wait.long" : "guard.wait.why")}</p>
        <p className="small muted">{t("guard.wait.keep")}</p>
      </div>
    </>
  );
}

/** While everything is cut off no site can be opened; the way out is on the WAF page. */
export function AllCut() {
  const t = useT();
  return <EmptyState kind="off" compact icon={Siren} title={t("guard.pub.cut.t")} desc={t("guard.pub.cut.d")} action={{ label: t("guard.pub.waf"), href: "#/waf" }} />;
}

/** What visitors get at an open address: the maintenance page, a question for a password, or the site itself. */
export function OpenNote({ maint, locked, open }: { maint: boolean; locked: boolean; /** what to say when the site is there for everyone */ open: string }) {
  const t = useT();
  if (maint) return <Alert tone="warn">{t("guard.pub.maint")} <a href="#/waf">{t("guard.pub.waf")}</a></Alert>;
  if (locked) return <p>{t("guard.pub.locked")}</p>;
  return <div className="alert alert-warn" role="alert">{open}</div>;
}
