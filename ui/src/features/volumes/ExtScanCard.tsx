import { useState } from "react";
import { Copy, FolderSearch, RotateCw, Usb } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card, Chip, EmptyState } from "../../ui";
import { ageLabel, isMasked, scanAge } from "../clean/model";
import { ListEmpty, ListSearch, Pager, useListView } from "../list/ListTools";
import { OK_MS, useExpire } from "../ui/useExpire";
import { fullness, usedPct, type Volume } from "./model";
import UsageRows from "./UsageRows";
import { fullPath, ROOT_FILES, type VolScan } from "./volscan";

export const EXT_LARGE_PAGE = 8;
const baseName = (p: string) => p.split("/").filter(Boolean).pop() ?? p;
const dirName = (p: string) =>
  p.split("/").filter(Boolean).slice(0, -1).join("/");

/**
 * Satu disk eksternal. Susunan: ringkasan kapasitas, lalu dua tampilan yang dipilih lewat tab
 * (pemakaian per folder, file besar) supaya keduanya tidak menumpuk dalam satu gulungan panjang.
 * Hasil telusur terakhir disimpan server, jadi kartu langsung terisi. Hanya membaca.
 */
export default function ExtScanCard({
  vol,
  scan,
  onDone,
}: {
  vol: Volume;
  scan?: VolScan;
  onDone: () => void;
}) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  useExpire(err, () => setErr(""));
  useExpire(note, () => setNote(""), OK_MS);
  const [view, setView] = useState<"dirs" | "large">("dirs");
  const lv = useListView(scan?.large ?? [], (r) => r.path, EXT_LARGE_PAGE);
  const now = Math.floor(Date.now() / 1000);
  // Folder kosong (mis. tempat sampah Windows) tidak membantu membaca pemakaian, jadi tidak ditampilkan.
  const dirs = (scan?.dirs ?? []).filter((r) => r.bytes > 0).map((r) => (r.name === ROOT_FILES ? { ...r, name: t("vol.scan.rootFiles") } : r));
  const pct = usedPct(vol);
  const tone = fullness(pct);
  const anyMasked = (scan?.large ?? []).some((r) => isMasked(r.path));
  const uid = `ext-${vol.mount.replace(/[^A-Za-z0-9]/g, "")}`;

  const run = () => {
    setBusy(true);
    setErr("");
    post<{ job: number }>("/api/sys/vol/scan", { mount: vol.mount })
      .then((r) =>
        trackJob(r.job, t("vol.scan.job", { name: vol.name }), () => {
          setBusy(false);
          onDone();
        }),
      )
      .catch((e) => {
        setErr(errText(e));
        setBusy(false);
      });
  };
  const copy = async (rel: string) => {
    const p = fullPath(vol.mount, rel);
    try {
      await navigator.clipboard.writeText(p);
      setNote(t("system.copied", { v: p }));
    } catch {
      setNote(t("system.clipFail"));
    }
  };
  const tabs = [
    { id: "dirs" as const, label: t("vol.scan.dirsN", { n: dirs.length }) },
    {
      id: "large" as const,
      label: scan?.large.length
        ? t("vol.scan.largeNs", {
            n: scan.large.length,
            size: fmtBytes(scan.large_total),
          })
        : t("vol.scan.largeN", { n: 0 }),
    },
  ];

  return (
    <Card
      className="ext-card"
      title={
        <span className="with-icon">
          <Usb aria-hidden="true" size={18} /> {vol.name}
        </span>
      }
      action={
        scan ? (
          <button className="btn" onClick={run} disabled={busy}>
            <RotateCw aria-hidden="true" size={14} />{" "}
            {busy ? t("vol.scan.busy") : t("vol.scan.again")}
          </button>
        ) : undefined
      }
    >
      <div className="ext-sum">
        <div className="row ext-chips">
          {vol.ssd !== null && (
            <Chip tone="mute">{vol.ssd ? "SSD" : "HDD"}</Chip>
          )}
          {vol.fs && <Chip tone="mute">{vol.fs}</Chip>}
          {vol.bus && <Chip tone="mute">{vol.bus}</Chip>}
        </div>
        <div
          className="vol-meter"
          role="img"
          aria-label={t("vol.aria", {
            name: vol.name,
            pct,
            free: fmtBytes(vol.free),
          })}
        >
          <span
            className={`vol-fill vol-${tone}`}
            style={{ width: `${Math.max(pct, 1)}%` }}
          />
        </div>
        <p className="small muted ext-detail">
          <span>
            {t("vol.detail", {
              used: fmtBytes(vol.used),
              total: fmtBytes(vol.total),
              free: fmtBytes(vol.free),
              pct,
            })}
          </span>
          {scan && (
            <span>{t("vol.scan.meta", { age: scanAge(scan.at, now) })}</span>
          )}
        </p>
      </div>

      {err && <Alert>{err}</Alert>}

      {!scan ? (
        <EmptyState kind="start" compact icon={FolderSearch} title={t("vol.scan.none")} desc={t("vol.scan.ro")} action={{ label: busy ? t("vol.scan.busy") : t("vol.scan.start"), onClick: run, disabled: busy }} />
      ) : (
        <div className="stack">
          {!scan.complete && <Alert tone="warn">{t("vol.scan.partial")}</Alert>}
          {scan.unreadable.length > 0 && (
            <Alert tone="warn">
              {t("vol.scan.unreadable", { list: scan.unreadable.join(", ") })}
            </Alert>
          )}

          <div
            className="seg ext-tabs"
            role="tablist"
            aria-label={t("vol.scan.viewAria", { name: vol.name })}
          >
            {tabs.map((x) => (
              <button
                key={x.id}
                id={`${uid}-${x.id}`}
                type="button"
                role="tab"
                aria-selected={view === x.id}
                aria-controls={`${uid}-panel`}
                tabIndex={view === x.id ? 0 : -1}
                className={view === x.id ? "on" : ""}
                onClick={() => setView(x.id)}
                onKeyDown={(e) => {
                  if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
                  e.preventDefault();
                  const n = view === "dirs" ? "large" : "dirs";
                  setView(n);
                  document.getElementById(`${uid}-${n}`)?.focus();
                }}
              >
                {x.label}
              </button>
            ))}
          </div>

          <div
            id={`${uid}-panel`}
            role="tabpanel"
            aria-labelledby={`${uid}-${view}`}
          >
            {view === "dirs" ? (
              dirs.length === 0 ? (
                <EmptyState kind="start" compact icon={FolderSearch} title={t("vol.scan.noDirs")} />
              ) : (
                <UsageRows
                  rows={dirs}
                  used={vol.used}
                  label={t("vol.scan.dirs")}
                />
              )
            ) : scan.large.length === 0 ? (
              <EmptyState kind="ok" compact title={t("vol.scan.noLarge")} />
            ) : (
              <div className="stack">
                <ListSearch
                  lv={lv}
                  label={t("system.cl.large.search")}
                  hint={t("system.cl.large.searchHint")}
                  minItems={EXT_LARGE_PAGE + 1}
                />
                {lv.filteredCount === 0 && <ListEmpty lv={lv} compact />}
                <ul className="lfiles">
                  {lv.view.rows.map((r) => {
                    const masked = isMasked(r.path);
                    const dir = dirName(r.path);
                    return (
                      <li key={r.path} className="lfile">
                        <div className="lfile-main">
                          <p className="lfile-name" title={r.path}>
                            {baseName(r.path)}
                          </p>
                          <p className="small muted lfile-dir">
                            {dir ? (
                              <span className="mono">{dir}</span>
                            ) : (
                              t("vol.scan.atRoot")
                            )}
                            {" · "}
                            {r.age_days < 1
                              ? t("system.cl.large.modToday")
                              : t("system.cl.large.mod", {
                                  age: ageLabel(r.age_days),
                                })}
                          </p>
                        </div>
                        <span className="lfile-size mono">
                          {fmtBytes(r.bytes)}
                        </span>
                        <button
                          type="button"
                          className="btn btn-icon"
                          onClick={() => void copy(r.path)}
                          disabled={masked}
                          title={
                            masked
                              ? t("system.cl.large.masked")
                              : t("system.cl.large.copy")
                          }
                          aria-label={
                            masked
                              ? t("system.cl.large.masked")
                              : t("system.cl.large.copyOf", {
                                  name: baseName(r.path),
                                })
                          }
                        >
                          <Copy aria-hidden="true" size={16} />
                        </button>
                      </li>
                    );
                  })}
                </ul>
                <Pager lv={lv} />
                {(anyMasked || scan.truncated) && (
                  <p className="small muted">
                    {anyMasked && t("vol.scan.maskedNote")}{" "}
                    {scan.truncated &&
                      t("system.cl.large.truncated", { n: scan.large.length })}
                  </p>
                )}
              </div>
            )}
          </div>
        </div>
      )}
      {note && (
        <p className="small muted" aria-live="polite">
          {note}
        </p>
      )}
    </Card>
  );
}
