import { useState } from "react";
import { HardDrive, Usb } from "lucide-react";
import { get, post } from "../../api";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { fmtBytes } from "../../lib";
import { jobFail } from "../php/reason";
import { Alert, Card, ConfirmDialog, State, Tag, useLoad } from "../../ui";
import { fsLabel } from "../backup/model";
import { useJobActive } from "../manage/busy";
import { useNoteExpire } from "../ui/useExpire";

export interface LocCand {
  target: string;
  name: string;
  fs: string | null;
  free: number | null;
  ok: boolean;
  reason: string;
}
export interface LocStatus {
  current: {
    kind: "internal" | "external" | "missing" | "broken";
    path: string;
    mount: string | null;
    name: string | null;
  };
  bytes: number;
  running: boolean;
  candidates: LocCand[];
  backup: { path: string; bytes: number; at: number | null } | null;
}

/** Bentuk JSON dari server dicek; yang salah bentuk dianggap tidak terbaca, bukan ditebak. */
export function parseLoc(v: unknown): LocStatus | null {
  const d = v as LocStatus | null;
  if (
    !d ||
    typeof d !== "object" ||
    !d.current ||
    typeof d.current.path !== "string" ||
    !Array.isArray(d.candidates)
  )
    return null;
  const okc = d.candidates.every(
    (c) =>
      c &&
      typeof c.target === "string" &&
      typeof c.name === "string" &&
      typeof c.ok === "boolean",
  );
  return okc
    ? {
        ...d,
        bytes: Number.isFinite(d.bytes) ? d.bytes : 0,
        backup: d.backup && typeof d.backup.path === "string" ? d.backup : null,
      }
    : null;
}

/**
 * Lokasi data Docker: image, container, dan volume (disk data VM Colima) disimpan di internal atau disk eksternal APFS.
 * Memindah adalah job di server: hentikan Docker, salin, cek per byte, alihkan, nyalakan lagi. Lokasi lama disimpan sebagai cadangan.
 */
export function DataLocation() {
  const t = useT();
  const q = useLoad(() => get<unknown>("/api/docker/location"));
  const d = parseLoc(q.data);
  const [pick, setPick] = useState("");
  const [ask, setAsk] = useState<"move" | "forget" | null>(null);
  const [sent, setSent] = useState(false);
  const [note, setNote] = useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  useNoteExpire(note, () => setNote(null));
  const jobActive = useJobActive();
  const target = d?.candidates.find((c) => c.target === pick && c.ok) ?? null;
  const cur = d?.current;
  const curName =
    cur?.kind === "internal"
      ? t("dev.docker.loc.internal")
      : (cur?.name ?? "?");
  // Pemindahan berjalan di server dan boleh ditinggal: sepulangnya ke halaman ini pilihannya tetap terkunci sampai jobnya selesai.
  const moving = d?.candidates.find((c) => jobActive(t("dev.docker.loc.job", { name: c.name })));
  const busy = sent || !!moving;

  const move = async () => {
    if (!target) return;
    const r = await post<{ job: number }>("/api/docker/location/move", {
      target: target.target,
    });
    setSent(true);
    setNote(null);
    trackJob(r.job, t("dev.docker.loc.job", { name: target.name }), (j) => {
      setSent(false);
      setNote(
        j.status === "ok"
          ? { tone: "ok", text: t("dev.docker.loc.moved", { name: target.name }) }
          : { tone: "bad", text: jobFail(j.output) },
      );
      setPick("");
      q.reload();
    });
  };
  const forget = async () => {
    await post("/api/docker/location/forget-backup", { confirm: "hapus" });
    setNote({ tone: "ok", text: t("dev.docker.loc.forgotten") });
    q.reload();
  };

  return (
    <Card
      title={t("dev.docker.loc.title")}
      action={
        cur && (cur.kind === "internal" || cur.kind === "external") ? (
          <Tag>{curName}</Tag>
        ) : null
      }
    >
      <State
        loading={q.loading && !q.data}
        error={q.error || (q.data && !d ? t("dev.docker.loc.unreadable") : "")}
        stale={!!d}
        onRetry={q.reload}
      >
        {d && cur && (
          <div className="stack">
            {note && <Alert tone={note.tone}>{note.text}</Alert>}
            {moving && <p className="small" role="status">{t("dev.docker.loc.moving", { name: moving.name })}</p>}
            {cur.kind === "missing" || cur.kind === "broken" ? (
              <Alert tone="warn">
                {t(
                  cur.kind === "broken"
                    ? "dev.docker.loc.broken"
                    : "dev.docker.loc.missing",
                  { path: cur.path },
                )}
              </Alert>
            ) : (
              <p className="small muted">
                {t("dev.docker.loc.now", {
                  name: curName,
                  size: fmtBytes(d.bytes),
                })}
              </p>
            )}
            {cur.kind === "external" && (
              <Alert tone="warn">
                {t("dev.docker.loc.extWarn", { name: curName })}
              </Alert>
            )}

            {(cur.kind === "internal" || cur.kind === "external") && (
              <fieldset className="loc-pick" disabled={busy}>
                <legend className="small">{t("dev.docker.loc.pick")}</legend>
                {d.candidates.map((c) => {
                  const Icon = c.target === "internal" ? HardDrive : Usb;
                  const name =
                    c.target === "internal"
                      ? t("dev.docker.loc.internal")
                      : c.name;
                  return (
                    <label
                      key={c.target}
                      className={`loc-opt${c.ok ? "" : " off"}${pick === c.target ? " on" : ""}`}
                    >
                      <input
                        type="radio"
                        name="docker-loc"
                        value={c.target}
                        checked={pick === c.target}
                        disabled={!c.ok}
                        onChange={() => setPick(c.target)}
                      />
                      <Icon size={18} aria-hidden="true" />
                      <span className="loc-txt">
                        <b>{name}</b>
                        <span className="small muted">
                          {[
                            fsLabel(c.fs ?? ""),
                            c.free !== null
                              ? t("vol.pick.free", { v: fmtBytes(c.free) })
                              : null,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                          {c.reason &&
                            ` · ${t(`dev.docker.loc.why.${c.reason}`)}`}
                        </span>
                      </span>
                    </label>
                  );
                })}
              </fieldset>
            )}
            {target && (
              <div className="row-end">
                <button
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => setAsk("move")}
                >
                  {t("dev.docker.loc.moveTo", {
                    name:
                      target.target === "internal"
                        ? t("dev.docker.loc.internal")
                        : target.name,
                  })}
                </button>
              </div>
            )}

            {d.backup && (
              <div className="loc-bak">
                <div>
                  <p className="small">
                    <b>
                      {t("dev.docker.loc.bakTitle", {
                        size: fmtBytes(d.backup.bytes),
                      })}
                    </b>
                  </p>
                  <p className="small muted mono wrap-any">{d.backup.path}</p>
                  <p className="small muted">{t("dev.docker.loc.bakHint")}</p>
                </div>
                <button
                  className="btn"
                  disabled={busy}
                  onClick={() => setAsk("forget")}
                >
                  {t("dev.docker.loc.bakDelete")}
                </button>
              </div>
            )}
          </div>
        )}
      </State>
      {ask === "move" && target && (
        <ConfirmDialog
          title={t("dev.docker.loc.confirmTitle", {
            name:
              target.target === "internal"
                ? t("dev.docker.loc.internal")
                : target.name,
          })}
          body={
            <div className="stack">
              <p>
                {t("dev.docker.loc.confirmBody", {
                  size: fmtBytes(d?.bytes ?? 0),
                })}
              </p>
              {d?.running && (
                <p className="small muted">{t("dev.docker.loc.confirmDown")}</p>
              )}
              {target.target !== "internal" && (
                <p className="small muted">{t("dev.docker.loc.confirmTcc")}</p>
              )}
            </div>
          }
          word={t("ops.bkl.moveWord")}
          verb={t("dev.docker.loc.confirmVerb")}
          onConfirm={move}
          onClose={() => setAsk(null)}
        />
      )}
      {ask === "forget" && d?.backup && (
        <ConfirmDialog
          title={t("dev.docker.loc.bakDelete")}
          body={
            <p>
              {t("dev.docker.loc.bakConfirm", {
                size: fmtBytes(d.backup.bytes),
                path: d.backup.path,
              })}
            </p>
          }
          word={t("ops.del.word")}
          verb={t("dev.docker.loc.bakDelete")}
          onConfirm={forget}
          onClose={() => setAsk(null)}
        />
      )}
    </Card>
  );
}
