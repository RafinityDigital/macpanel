import { useState } from "react";
import { Copy, FolderTree, Usb } from "lucide-react";
import { errText, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { Alert, Card } from "../../ui";
import { ageLabel, isMasked, scanAge } from "../clean/model";
import { ListSearch, Pager, useListView } from "../list/ListTools";
import type { Volume } from "./model";
import { fullPath, type VolScan } from "./volscan";

export const EXT_LARGE_PAGE = 8;
const baseName = (p: string) => p.split("/").filter(Boolean).pop() ?? p;

/**
 * Satu disk eksternal: pemakaian per folder di akar disk dan file besar, dari satu kali telusur di latar.
 * Hasil terakhir disimpan server, jadi kartu langsung terisi tanpa menelusuri ulang. Hanya membaca.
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
  const lv = useListView(scan?.large ?? [], (r) => r.path, EXT_LARGE_PAGE);
  const now = Math.floor(Date.now() / 1000);
  // Folder kosong (mis. tempat sampah Windows) tidak membantu membaca pemakaian, jadi tidak ditampilkan.
  const dirs = (scan?.dirs ?? []).filter((r) => r.bytes > 0);
  const max = Math.max(1, ...dirs.map((r) => r.bytes));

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

  return (
    <Card
      title={
        <span className="with-icon">
          <Usb aria-hidden="true" size={18} /> {vol.name}
        </span>
      }
      action={
        <button className="btn btn-primary" onClick={run} disabled={busy}>
          {busy
            ? t("vol.scan.busy")
            : scan
              ? t("vol.scan.again")
              : t("vol.scan.start")}
        </button>
      }
    >
      <p className="small muted">
        {t("vol.scan.intro", {
          used: fmtBytes(vol.used),
          total: fmtBytes(vol.total),
          free: fmtBytes(vol.free),
        })}
      </p>
      {err && <Alert>{err}</Alert>}
      {!scan ? (
        <p className="muted">{t("vol.scan.none")}</p>
      ) : (
        <div className="stack">
          {!scan.complete && <Alert tone="warn">{t("vol.scan.partial")}</Alert>}
          {scan.unreadable.length > 0 && (
            <Alert tone="warn">
              {t("vol.scan.unreadable", { list: scan.unreadable.join(", ") })}
            </Alert>
          )}
          <p className="small muted">
            {t("vol.scan.meta", { age: scanAge(scan.at, now) })}
          </p>

          <h3 className="sub-h with-icon">
            <FolderTree aria-hidden="true" size={16} /> {t("vol.scan.dirs")}
          </h3>
          {dirs.length === 0 ? (
            <p className="muted small">{t("vol.scan.noDirs")}</p>
          ) : (
            <ul className="bars">
              {dirs.map((r) => (
                <li key={r.name} className="bar-row">
                  <span className="mono bar-name">{r.name}</span>
                  <span className="bar-track" aria-hidden="true">
                    <span
                      className="bar-fill"
                      style={{
                        width: `${Math.max(1, (r.bytes / max) * 100)}%`,
                      }}
                    />
                  </span>
                  <span className="mono bar-val">{fmtBytes(r.bytes)}</span>
                </li>
              ))}
            </ul>
          )}

          <h3 className="sub-h">{t("vol.scan.large")}</h3>
          {scan.large.length === 0 ? (
            <p className="muted small">{t("vol.scan.noLarge")}</p>
          ) : (
            <>
              <p className="small muted">
                {t("vol.scan.largeMeta", {
                  n: scan.large.length,
                  size: fmtBytes(scan.large_total),
                })}
              </p>
              <ListSearch
                lv={lv}
                label={t("system.cl.large.search")}
                hint={t("system.cl.large.searchHint")}
                minItems={EXT_LARGE_PAGE + 1}
              />
              <ul className="cgrid">
                {lv.view.rows.map((r) => (
                  <li key={r.path} className="crow crow-act">
                    <div>
                      <p className="clean-name mono wrap-any">{r.path}</p>
                      <p className="small muted">
                        {r.age_days < 1
                          ? t("system.cl.large.modToday")
                          : t("system.cl.large.mod", {
                              age: ageLabel(r.age_days),
                            })}
                      </p>
                    </div>
                    <span className="mono csize">{fmtBytes(r.bytes)}</span>
                    {isMasked(r.path) ? (
                      <p className="small muted csize-note">
                        {t("system.cl.large.masked")}
                      </p>
                    ) : (
                      <button
                        className="btn btn-sm"
                        onClick={() => void copy(r.path)}
                        aria-label={t("system.cl.large.copyOf", {
                          name: baseName(r.path),
                        })}
                      >
                        <Copy aria-hidden="true" size={14} />{" "}
                        {t("system.cl.large.copy")}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              <Pager lv={lv} />
              {scan.truncated && (
                <p className="small muted">
                  {t("system.cl.large.truncated", { n: scan.large.length })}
                </p>
              )}
            </>
          )}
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
