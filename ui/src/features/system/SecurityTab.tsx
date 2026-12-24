import { useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { get } from "../../api";
import { useT } from "../../i18n";
import { Alert, Card, Chip, State, useLoad, usePoll } from "../../ui";
import ExposureCard from "../exposure/ExposureCard";
import { sshOn, type ExView } from "../exposure/model";
import BlockedPortsCard, { PendingChange } from "../firewall/BlockedPortsCard";
import type { FwStatus } from "../firewall/model";
import { keyOnly, sshState, type SecInfo } from "./ssh";

// Ikon: ShieldCheck = siapa yang boleh masuk lewat SSH.

/**
 * Tab Firewall & port: apa yang terbuka, apa yang diblokir, lalu siapa yang bisa login lewat SSH.
 * Tiap data punya permintaannya sendiri: satu yang gagal tidak boleh menyembunyikan tombol Pertahankan.
 * Status firewall dan daftar port terbuka dipakai dua kartu, jadi dibaca sekali di sini.
 */
export default function SecurityTab() {
  const [pollMs, setPollMs] = useState(30000);
  const fw = usePoll(() => get<FwStatus>("/api/firewall"), pollMs);
  // Data berubah tiap 5 menit di server; 60 detik cukup untuk melihat hasil setelah mengubah tanda.
  const ex = usePoll(() => get<ExView>("/api/exposure"), 60000);
  const sec = useLoad(() => get<SecInfo>("/api/sys/security"));
  const waiting = !!fw.data?.helper.pending;
  useEffect(() => {
    setPollMs(waiting ? 4000 : 30000);
  }, [waiting]);
  return (
    <div className="stack-l">
      <PendingChange until={fw.data ? (fw.data.helper.pending?.until ?? null) : undefined} reload={fw.reload} />
      <ExposureCard q={ex} fw={fw.data} fwReload={fw.reload} sshKeyOnly={keyOnly(sec.data)} />
      <BlockedPortsCard q={fw} />
      <SshCard q={sec} on={sshOn(ex.data)} />
    </div>
  );
}

/** `on`: SSH sedang menyala; null bila belum diketahui. Saat mati, "Diizinkan" bukan celah, jadi tidak diberi nada bahaya. */
function SshCard({ q, on }: { q: { data: SecInfo | null; error: string; loading: boolean; reload: () => Promise<void> }; on: boolean | null }) {
  const t = useT();
  const d = q.data;
  const rows = d
    ? ([
        ["system.sec.pw", sshState("password", d.ssh.password_auth)],
        ["system.sec.root", sshState("root", d.ssh.root_login)],
        ["system.sec.kbd", sshState("kbd", d.ssh.kbd_interactive)],
      ] as const)
    : [];
  return (
    <Card title={t("system.sec.hardening")} icon={ShieldCheck}>
      <State loading={q.loading && !d} error={q.error} stale={!!d} onRetry={q.reload}>
        {d && (
          <div className="stack">
            <p className={on === false ? "" : "small muted"}>{t(on === null ? "system.sec.introPlain" : on ? "system.sec.intro" : "system.sec.introOff")}</p>
            <ul className="list">
              {rows.map(([label, s]) => (
                <li key={label} className="list-row"><span>{t(label)}</span><Chip tone={on === false ? "mute" : s.tone}>{s.text}</Chip></li>
              ))}
              <li className="list-row">
                <span>{t("system.sec.fw")}</span>
                <Chip tone={d.firewall ? "ok" : "warn"}>{t(d.firewall === null ? "system.sec.fwUnknown" : d.firewall ? "system.sec.on" : "system.sec.off")}</Chip>
              </li>
            </ul>
            {d.ssh.unreadable.length > 0 && <Alert tone="warn">{t("system.sec.unreadable", { list: d.ssh.unreadable.join(", ") })}</Alert>}
            <p className="small muted">{t("system.sec.how")}</p>
          </div>
        )}
      </State>
    </Card>
  );
}
