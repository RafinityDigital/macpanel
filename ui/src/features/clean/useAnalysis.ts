import { useCallback, useRef, useState } from "react";
import { errText, post } from "../../api";
import { t } from "../../i18n";
import { trackJob } from "../../jobs";

const SCANS = [
  { path: "/api/sys/disk/recount", label: "system.disk.job" },
  { path: "/api/clean/scan", label: "system.cl.job.scan" },
  { path: "/api/clean/purge/scan", label: "system.cl.pg.job" },
  { path: "/api/clean/apps/scan", label: "system.cl.ap.job" },
  { path: "/api/clean/large/scan", label: "system.cl.large.job" },
] as const;

export interface Analysis {
  /** Naik tiap kali satu pemindaian selesai: bagian yang menampilkan hasilnya memuat ulang. */
  tick: number;
  /** Naik sekali setelah semua pemindaian selesai: untuk bagian tanpa pemindaian sendiri (installer, pemeliharaan), yang dibaca langsung. */
  round: number;
  busy: boolean;
  error: string;
  /** Semua pemindaian disk internal sekaligus. */
  all: () => void;
  /** Hanya cache: dipakai setelah pembersihan supaya ukurannya benar lagi. */
  caches: () => void;
}

/** Satu tombol "Analisis ulang" untuk semua bagian. Pemindaian yang gagal tidak menghentikan yang lain dan disebut namanya. */
export function useAnalysis(): Analysis {
  const [tick, setTick] = useState(0);
  const [round, setRound] = useState(0);
  const [left, setLeft] = useState(0);
  const [failed, setFailed] = useState<string[]>([]);
  const running = useRef(0);
  const start = useCallback(async (list: readonly (typeof SCANS)[number][]) => {
    if (running.current > 0) return;
    running.current = list.length;
    setLeft(list.length);
    setFailed([]);
    const done = (why?: string) => {
      running.current -= 1;
      setLeft(running.current);
      setTick((n) => n + 1);
      if (running.current === 0) setRound((n) => n + 1);
      if (why) setFailed((f) => [...f, why]);
    };
    for (const s of list) {
      try {
        const r = await post<{ job: number }>(s.path, {});
        trackJob(r.job, t(s.label), (j) => done(j.status === "ok" ? undefined : t(s.label)));
      } catch (e) {
        done(`${t(s.label)} (${errText(e)})`);
      }
    }
  }, []);
  return {
    tick,
    round,
    busy: left > 0,
    error: failed.length ? t("system.an.failed", { list: failed.join("; ") }) : "",
    all: () => void start(SCANS),
    caches: () => void start([SCANS[1]]),
  };
}
