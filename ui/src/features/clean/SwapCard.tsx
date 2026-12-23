import { useEffect, useState } from "react";
import { ArrowLeftRight, RotateCw } from "lucide-react";
import { post } from "../../api";
import { fmtMem, prefersReducedMotion } from "../../lib";
import { t as tr, useT } from "../../i18n";
import { Alert, Card, ConfirmDialog, EmptyState } from "../../ui";
import { OK_MS, useExpire } from "../ui/useExpire";
import { restartEffectKey, SWAP_HOLD_MB, swapLeftover, type MemSwap, type SwapHolder } from "./model";

// Kartu swap di tab Memori. Tujuan: menjawab "siapa yang memegang swap, dan apa yang bisa saya lakukan".
// Peringatan swap tertinggal (Go: hardware.SwapHoldLink) menautkan ke #/sistem/memori/swap; kartu menggulir ke dirinya.

export const SWAP_ANCHOR = "mem-swap";

const mb = (v: number | null | undefined) => (v == null ? tr("fmt.na") : fmtMem(v * 1048576));
const linked = () => location.hash.split("/")[3] === "swap";

function Advice({ h, onRestart }: { h: SwapHolder; onRestart: (h: SwapHolder) => void }) {
  const t = useT();
  if (h.kind === "service" && h.restart && h.service)
    return (
      <button className="btn btn-sm" onClick={() => onRestart(h)}>
        <RotateCw size={16} aria-hidden="true" /> {t("apps.restart")}<span className="sr"> {h.label ?? h.name}</span>
      </button>
    );
  const key = h.kind === "service" ? "system.swap.adv.managed" : h.kind === "app" ? "system.swap.adv.app" : h.kind === "daemon" ? "system.swap.adv.daemon" : "system.swap.adv.system";
  return <span className="small muted">{t(key)}</span>;
}

export default function SwapCard({ swap, onChanged }: { swap: MemSwap; onChanged: () => void }) {
  const t = useT();
  const [restart, setRestart] = useState<SwapHolder | null>(null);
  const [note, setNote] = useState("");
  useExpire(note, () => setNote(""), OK_MS);
  const [open, setOpen] = useState(linked);
  useEffect(() => {
    // Saat pertama tampil dan saat tautan peringatan diklik dari halaman ini juga (kartu tidak dipasang ulang).
    // Pendengar Shell (scroll ke atas) terdaftar lebih dulu, jadi gulir ini menang.
    const go = () => {
      if (!linked()) return;
      setOpen(true);
      document.getElementById(SWAP_ANCHOR)?.scrollIntoView?.({ block: "start", behavior: prefersReducedMotion() ? "auto" : "smooth" });
    };
    go();
    addEventListener("hashchange", go);
    return () => removeEventListener("hashchange", go);
  }, []);
  // Tekanan memori sudah dijawab kartu Memori; di sini hanya swap. Di bawah ambang peringatan tidak ada yang perlu dikerjakan: cukup satu baris.
  const low = swap.used_mb != null && swap.used_mb <= SWAP_HOLD_MB;
  const usage = swap.total_mb ? t("system.swap.of", { used: mb(swap.used_mb), total: mb(swap.total_mb) }) : mb(swap.used_mb);
  const kindLabel = (h: SwapHolder) =>
    h.kind === "service" ? t("system.swap.kind.service") : t(`system.swap.kind.${h.kind}` as "system.swap.kind.app");
  const holders = (
    <div className="stack">
      <p className="small muted">{t("system.swap.explain")}</p>
      <h3 className="h3">{t("system.swap.holders")}</h3>
      {!swap.holders_ok ? (
        <p className="small muted">{t("system.swap.unread")}</p>
      ) : swap.holders.length === 0 ? (
        <EmptyState kind="ok" compact title={t("system.swap.holdersNone", { mb: swap.min_mb })} />
      ) : (
        <div className="tbl-wrap">
          <table className="tbl tbl-stack">
            <caption className="sr">{t("system.swap.caption")}</caption>
            <thead>
              <tr>
                <th scope="col">{t("system.swap.col.proc")}</th>
                <th scope="col">{t("system.swap.col.cmprs")}</th>
                <th scope="col">RAM</th>
                <th scope="col"><span className="sr">{t("system.action")}</span></th>
              </tr>
            </thead>
            <tbody>
              {swap.holders.map((h) => (
                <tr key={`${h.kind}-${h.service ?? h.pid}`}>
                  <th scope="row" className="swap-name">
                    <span className="swap-proc block">{h.kind === "service" ? (h.label ?? h.name) : h.name}</span>
                    <span className="small muted block">
                      {kindLabel(h)}
                      {(h.procs ?? 1) > 1 ? ` · ${t("system.swap.procs", { n: h.procs ?? 1 })}` : ` · PID ${h.pid}`}
                    </span>
                  </th>
                  <td data-label={t("system.swap.col.cmprs")} className="mono">{mb(h.cmprs_mb)}</td>
                  <td data-label="RAM" className="mono">{mb(h.mem_mb)}</td>
                  <td className="cell-end"><Advice h={h} onRestart={setRestart} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {swap.holders_ok && swap.holders.length > 0 && <p className="small muted">{t("system.swap.colNote", { mb: swap.min_mb })}</p>}
    </div>
  );
  return (
    <div id={SWAP_ANCHOR} className="swap-anchor">
      <Card title={t("system.swap.title")} icon={ArrowLeftRight}>
        <div className="stack">
          <p>{swap.used_mb === 0 ? t("system.swap.zero") : t(low ? "system.swap.low" : "system.swap.high", { usage })}</p>
          {swapLeftover(swap) && <Alert tone="warn">{t("system.swap.leftover")}</Alert>}
          {note && <Alert tone="ok">{note}</Alert>}
          {low ? (
            <details className="px-more" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
              <summary>{t("system.swap.more")}</summary>
              {holders}
            </details>
          ) : (
            holders
          )}
        </div>
      </Card>

      {restart && restart.service && (
        <ConfirmDialog
          title={t("apps.confirm.restart", { name: restart.label ?? restart.name })}
          word={restart.service}
          verb={t("apps.restart")}
          body={
            <p>
              {t("system.swap.fx.free", { name: restart.label ?? restart.name, mb: mb(restart.cmprs_mb) })} {t(restartEffectKey(restart.service))} {t("common.reauth")}
            </p>
          }
          onConfirm={async () => {
            await post(`/api/services/${restart.service}/restart`, {});
            setNote(t("apps.restarted", { name: restart.label ?? restart.name }));
            setTimeout(onChanged, 1500); // macOS butuh sesaat untuk menghitung ulang swap setelah proses lama keluar
          }}
          onClose={() => setRestart(null)}
        />
      )}
    </div>
  );
}
