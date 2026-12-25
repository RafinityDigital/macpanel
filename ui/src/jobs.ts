import { useSyncExternalStore } from "react";
import { get } from "./api";
import { t } from "./i18n";
import { failReason, jobStatusText, labOutput, summaryLine, type SumLine } from "./serverText";

export type JobStatus = "antre" | "berjalan" | "ok" | "gagal" | "timeout" | "terputus" | "sebagian";

export interface TrackedJob {
  id: number;
  label: string;
  status: JobStatus;
  output: string;
  dismissed: boolean;
  /** Detik unix (jam server) saat job dibuat / mulai berjalan; 0 = belum diketahui. */
  at: number;
  started: number;
  /** Aksi mentah server ("update_apply gh"); "" sebelum jawaban pertama. */
  action?: string;
}

/** Baris dari /api/jobs/active dan /api/jobs. */
export interface JobRowInfo {
  id: number;
  at: number;
  started: number;
  ended: number;
  action: string;
  status: JobStatus;
  user: string;
  code: number;
  size: number;
  /** Alasan satu baris untuk job yang gagal (teks server; tampilkan lewat failReason). */
  reason?: string;
}

export const isActive = (s: string): boolean => s === "antre" || s === "berjalan";

let jobs: TrackedJob[] = [];
const listeners = new Set<() => void>();
const emit = () => {
  jobs = [...jobs];
  listeners.forEach((l) => l());
};

export const useTrackedJobs = () =>
  useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => jobs,
  );

/** Daftar saat ini tanpa langganan; dipakai tes. */
export const snapshotJobs = (): readonly TrackedJob[] => jobs;

export function dismissJob(id: number) {
  const j = jobs.find((x) => x.id === id);
  if (j) j.dismissed = true;
  emit();
}

/** Selisih jam server terhadap jam browser (detik), diperbarui tiap sinkronisasi. Dipakai agar lama berjalan tidak salah bila jam kedua mesin beda. */
let serverOffset = 0;
export const serverNow = (): number => Math.floor(Date.now() / 1000) + serverOffset;

/** Lama sebuah job sudah berjalan (atau menunggu), dalam detik, tidak pernah negatif. */
export function elapsedSec(j: Pick<TrackedJob, "at" | "started" | "status">): number {
  const from = j.status === "antre" ? j.at : j.started || j.at;
  return from ? Math.max(0, serverNow() - from) : 0;
}

/** 75 -> "1m 15s", 3700 -> "1h 01m". Netral bahasa. */
export function fmtDur(sec: number): string {
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}

/** Nama aksi mentah ("docker_app_install phpmyadmin") menjadi kalimat bila ada terjemahannya; bila tidak, tampil apa adanya.
 *  Aksi yang sama dengan arti berbeda saat ada detail (docker_start tanpa detail = Docker, dengan detail = container) memakai kunci .with. */
export function jobLabel(action: string): string {
  const sp = action.indexOf(" ");
  const act = sp < 0 ? action : action.slice(0, sp);
  const detail = sp < 0 ? "" : action.slice(sp + 1);
  const withKey = `job.${act}.with`;
  const key = detail && t(withKey) !== withKey ? withKey : `job.${act}`;
  const s = t(key, { detail });
  return s === key ? action : s.trim();
}

/** Baris ringkasan hasil (OK:/GAGAL:/PERINGATAN KERAS:/...) dari keluaran job, diterjemahkan; paling banyak `max` baris terakhir.
 *  Keluaran mentah lab tetap ditampilkan apa adanya di bawahnya. */
export function jobSummary(out: string, max = 4): SumLine[] {
  const rows: SumLine[] = [];
  for (const l of out.split("\n")) {
    const s = summaryLine(l);
    if (s) rows.push(s);
  }
  return rows.slice(-max);
}

/** Baris terakhir untuk progres singkat, dalam bahasa UI bila dikenal; keluaran alat lain apa adanya. */
export function lastLineText(out: string): string {
  const l = lastLine(out);
  const s = l ? summaryLine(l) : null;
  return s ? `${s.label}: ${s.text}` : labOutput(l);
}

/** Why a job failed, in one sentence: the last refusal of `lab`, otherwise the last line. The whole log of Composer or PECL runs to thousands of lines. */
export function jobReason(out: string): string {
  const lab = out.split("\n").filter((l) => l.startsWith("lab: ")).pop();
  return (lab ? failReason(lab) : lastLineText(out)).trim();
}

export { failReason, jobStatusText };

/** Satu baris terakhir yang berisi sesuatu, untuk menampilkan progres singkat. */
export function lastLine(out: string): string {
  const lines = out.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    const l = lines[i].trim();
    if (l) return l;
  }
  return "";
}

const trackedPoll = new Set<number>();

/** Pantau job asinkron sampai selesai, lalu panggil onDone: tiap 1,5 detik, dan setelah 35 menit tiap 15 detik.
 *  Tidak pernah berhenti selama job masih aktif, karena tombol yang menunggunya tidak akan pulih. */
export function trackJob(id: number, label: string, onDone?: (j: TrackedJob) => void) {
  const j: TrackedJob = { id, label, status: "antre", output: "", dismissed: false, at: 0, started: 0 };
  jobs = [j, ...jobs.filter((x) => x.id !== id)];
  emit();
  trackedPoll.delete(id);
  poll(j, onDone);
  void syncActiveJobs();
}

function poll(j: TrackedJob, onDone?: (j: TrackedJob) => void) {
  if (trackedPoll.has(j.id)) return;
  trackedPoll.add(j.id);
  const started = Date.now();
  const tick = async () => {
    try {
      const r = await get<{ status: JobStatus; output: string; at?: number; started?: number; action?: string }>(`/api/jobs/${j.id}`);
      j.status = r.status;
      j.output = r.output;
      if (r.action) j.action = r.action;
      if (r.at) j.at = r.at;
      if (r.started) j.started = r.started;
    } catch {
      /* jaringan putus sebentar: coba lagi */
    }
    emit();
    if (j.status === "ok") setTimeout(() => dismissJob(j.id), 8000); // yang sukses hilang sendiri; gagal/timeout tetap sampai ditutup
    if (isActive(j.status)) {
      setTimeout(tick, Date.now() - started < 35 * 60 * 1000 ? 1500 : 15_000);
    } else {
      trackedPoll.delete(j.id);
      onDone?.(j);
    }
  };
  setTimeout(tick, 600);
}

/**
 * Samakan baki dengan server: job yang antre/berjalan tetapi belum dipantau di tab ini (halaman dimuat ulang, tab lain,
 * perangkat lain) dipantau lagi. Job yang sudah dipantau hanya diperbarui waktunya.
 */
export async function syncActiveJobs(): Promise<void> {
  let r: { jobs: JobRowInfo[]; now?: number };
  try {
    r = await get<{ jobs: JobRowInfo[]; now?: number }>("/api/jobs/active");
  } catch {
    return;
  }
  if (r.now) serverOffset = r.now - Math.floor(Date.now() / 1000);
  let changed = false;
  for (const row of r.jobs ?? []) {
    const have = jobs.find((x) => x.id === row.id);
    if (have) {
      if (!have.action) {
        have.action = row.action;
        changed = true;
      }
      if (have.at !== row.at || have.started !== row.started) {
        have.at = row.at;
        have.started = row.started;
        changed = true;
      }
      // Jawaban yang disusun sebelum pekerjaannya selesai tidak boleh menghidupkannya lagi: pemantauannya sudah berhenti, jadi "Berjalan" akan menetap.
      if (isActive(row.status) && isActive(have.status) && have.status !== row.status) {
        have.status = row.status;
        changed = true;
      }
      continue;
    }
    const j: TrackedJob = { id: row.id, label: jobLabel(row.action), status: row.status, output: "", dismissed: false, at: row.at, started: row.started, action: row.action };
    jobs = [j, ...jobs];
    changed = true;
    poll(j);
  }
  if (changed) emit();
}
