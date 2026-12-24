// Model murni (tanpa React) untuk cakupan "Semua aplikasi" (TUN). Diuji di tunModel.test.ts.

export type TunState = "absent" | "off" | "starting" | "trial" | "on" | "held" | "waiting" | "failed" | "unknown";

/** `lab tun status`. Saat belum terpasang hanya tiga isian pertama yang ada. */
export interface TunStatus {
  installed: boolean;
  state: TunState;
  /** Lama percobaan dalam detik; ditegakkan layanan root, di sini hanya untuk ditampilkan. */
  trial: number;
  /** Kode alasan (err.tun.<kode>), atau "stopped" / "timeout" yang bukan masalah. */
  reason?: string;
  strict?: boolean;
  /** UDP ikut lewat koneksi. false = ditolak, karena koneksinya tidak terbukti membawanya. */
  udp?: boolean;
  /** Koneksi yang dipakai menjawab pada uji terakhir. */
  answers?: boolean;
  left?: number;
  changed?: string;
  /** Yang gagal adalah mode yang sudah dipertahankan, bukan percobaan. */
  kept?: boolean;
  /** Id koneksi yang dipakai. */
  source?: string | null;
  outdated?: boolean;
  loaded?: boolean;
  folder?: string;
}

/** Lalu lintas semua aplikasi sedang lewat koneksi, atau ditahan. */
export const tunActive = (s?: TunStatus | null) => !!s && ["starting", "trial", "on", "held"].includes(s.state);
/** Masih menyala dari sudut pengguna, termasuk yang terjeda atau tidak memberi kabar: sakelar harus bisa mematikannya. */
export const tunEngaged = (s?: TunStatus | null) => tunActive(s) || s?.state === "waiting" || s?.state === "unknown";
export const needsSetup = (s: TunStatus) => !s.installed || !!s.outdated || s.loaded === false;
/** Alasan yang perlu dibaca pengguna; dimatikan sendiri dan percobaan yang habis waktunya punya kalimat sendiri. */
export const problem = (s: TunStatus) => (s.reason && !["stopped", "timeout"].includes(s.reason) ? s.reason : "");
/** Hasil percobaan terakhir masih perlu dilihat, jadi pilihannya tetap di "Semua aplikasi" walau sudah mati. */
export const lastWord = (s?: TunStatus | null) => !!s && (s.state === "failed" || (s.state === "off" && !!s.reason && s.reason !== "stopped"));

/** 161 -> "2:41". */
export const clock = (s: number) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.max(0, Math.floor(s)) % 60).padStart(2, "0")}`;

export const SCRIPT = "~/macpanel-semua-aplikasi.sh";
export const SETUP = [`lab tun script install > ${SCRIPT}`, `less ${SCRIPT}`, `sudo /bin/bash ${SCRIPT}`] as const;
