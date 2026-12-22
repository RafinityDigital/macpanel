import type { ReactNode } from "react";
import { fmtTime } from "../../api";
import { localeTag, useT } from "../../i18n";
import { fmtAgo, fmtUptime } from "../../lib";
import { Chip } from "../../ui";
import { countryName, internalAccess, type EgressSource } from "./egressModel";

const ACCESS_TONE = { blocked: "ok", open: "warn", unknown: "mute" } as const;

/** Hasil ukur terakhir tiap sumber, ditambah riwayat sambungan untuk tunnel VPS. Tidak memanggil layanan luar. */
export default function SourceFacts({ s }: { s: EgressSource }) {
  const t = useT();
  const c = s.check;
  const vps = s.kind === "ssh";
  if (!c && !vps) return null;
  const now = Date.now() / 1000;
  const access = internalAccess(c);
  const country = countryName(c?.country, localeTag());
  return (
    <div className="px-facts">
      <dl>
        {vps && s.alive && s.since != null && <Fact k={t("vps.f.up")}>{fmtUptime(now - s.since)}</Fact>}
        {vps && <Fact k={t("vps.f.down")}>{s.last_down == null ? t("vps.f.downNever") : s.down_approx ? t("vps.f.downBefore", { time: fmtTime(s.last_down) }) : fmtTime(s.last_down)}</Fact>}
        {c && <Fact k={t("vps.f.ip")}><span className="mono">{c.via}</span></Fact>}
        {country && <Fact k={t("vps.f.country")}>{country}</Fact>}
        {c?.ms != null && <Fact k={t("vps.f.ms")}>{c.ms} ms</Fact>}
        {access && <Fact k={t("vps.f.access")}><Chip tone={ACCESS_TONE[access]}>{t(`vps.access.${access}`)}</Chip></Fact>}
      </dl>
      <p className="small muted">{c ? t("vps.f.measured", { ago: fmtAgo(now - c.at) }) : t("vps.f.unmeasured")}</p>
      {access === "open" && <p className="small">{t(s.managed ? "vps.access.openManaged" : "vps.access.openManual")}</p>}
    </div>
  );
}

function Fact({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div>
      <dt>{k}</dt>
      <dd>{children}</dd>
    </div>
  );
}
