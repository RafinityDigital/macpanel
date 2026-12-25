import type { ReactNode } from "react";
import { localeTag, useT } from "../../i18n";
import { fmtAgo } from "../../lib";
import { countryName, type EgressSource } from "./egressModel";

/** The last measurement of the connection. Does not call any outside service. */
export default function SourceFacts({ s }: { s: EgressSource }) {
  const t = useT();
  const c = s.check;
  if (!c) return null;
  const country = countryName(c.country, localeTag());
  return (
    <div className="px-facts">
      <dl>
        <Fact k={t("proxy.f.ip")}><span className="mono">{c.via}</span></Fact>
        {country && <Fact k={t("proxy.f.country")}>{country}</Fact>}
        {c.ms != null && s.kind !== "proxy" && <Fact k={t("proxy.f.ms")}>{c.ms} ms</Fact>}
      </dl>
      <p className="small muted">{t("proxy.f.measured", { ago: fmtAgo(Date.now() / 1000 - c.at) })}</p>
    </div>
  );
}

export function Fact({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div>
      <dt>{k}</dt>
      <dd>{children}</dd>
    </div>
  );
}
