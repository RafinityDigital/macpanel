import { HardDrive, Usb } from "lucide-react";
import { useT } from "../../i18n";
import { fmtBytes } from "../../lib";
import { ScrollRow } from "../../tabicons";
import type { Volume } from "./model";
import { pickable, type DiskSel } from "./volscan";

/**
 * Pemilih disk untuk tab Ruang dan memori: Semua, disk internal, lalu tiap disk eksternal yang sedang terbaca.
 * Daftar dibangun dari disk yang terpasang sekarang, jadi disk baru muncul sendiri dan disk yang dicabut hilang.
 */
export default function DiskPicker({
  vols,
  sel,
  onSel,
}: {
  vols: Volume[];
  sel: DiskSel;
  onSel: (s: DiskSel) => void;
}) {
  const t = useT();
  const p = pickable(vols);
  const internal = p.find((v) => v.kind === "internal");
  const opts: { id: DiskSel; label: string; sub: string; ext: boolean }[] = [
    {
      id: "all",
      label: t("vol.pick.all"),
      sub: t("vol.pick.allSub", { n: p.length }),
      ext: false,
    },
    ...(internal
      ? [
          {
            id: "internal" as DiskSel,
            label: t("vol.pick.internal"),
            sub: t("vol.pick.free", { v: fmtBytes(internal.free) }),
            ext: false,
          },
        ]
      : []),
    ...p
      .filter((v) => v.kind === "external")
      .map((v) => ({
        id: v.mount as DiskSel,
        label: v.name,
        sub: t("vol.pick.free", { v: fmtBytes(v.free) }),
        ext: true,
      })),
  ];
  const onKey = (e: React.KeyboardEvent, i: number) => {
    let k = i;
    if (e.key === "ArrowRight" || e.key === "ArrowDown")
      k = (i + 1) % opts.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp")
      k = (i - 1 + opts.length) % opts.length;
    else return;
    e.preventDefault();
    onSel(opts[k].id);
    document.getElementById(`dpick-${k}`)?.focus();
  };
  return (
    <section className="dpick-wrap" aria-label={t("vol.pick.aria")}>
      <p className="small muted dpick-label">{t("vol.pick.label")}</p>
      <ScrollRow
        className="dpick"
        role="radiogroup"
        aria-label={t("vol.pick.aria")}
        activeKey={sel}
        prevLabel={t("vol.pick.prev")}
        nextLabel={t("vol.pick.next")}
      >
        {opts.map((o, i) => {
          const on = o.id === sel;
          const Icon = o.ext ? Usb : HardDrive;
          return (
            <button
              key={o.id}
              id={`dpick-${i}`}
              type="button"
              role="radio"
              aria-checked={on}
              tabIndex={on ? 0 : -1}
              className={`dpick-opt${on ? " on" : ""}`}
              onClick={() => onSel(o.id)}
              onKeyDown={(e) => onKey(e, i)}
            >
              {o.id !== "all" && <Icon size={16} aria-hidden="true" />}
              <span className="dpick-txt">
                <b>{o.label}</b>
                <span className="dpick-sub">{o.sub}</span>
              </span>
            </button>
          );
        })}
      </ScrollRow>
    </section>
  );
}
