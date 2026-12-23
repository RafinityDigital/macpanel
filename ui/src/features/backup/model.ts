/** Lokasi backup tunggal: tipe dari `lab backup loc list` dan aturan pilih/pindah. Daftar disk berasal dari sistem, tidak ada nama yang ditulis tetap. */

export const INTERNAL = "internal";

export interface BackupLoc {
  id: string;
  /** Nama disk (dari /Volumes); kosong untuk disk internal. */
  name: string;
  kind: "internal" | "external";
  mounted: boolean;
  active: boolean;
  /** Jumlah backup tercatat di katalog untuk lokasi ini. */
  count: number;
  fs: string;
  total: number;
  free: number;
  writable: boolean;
  /** Format tanpa izin berkas (exFAT/FAT/NTFS): isi backup bisa dibaca siapa pun yang mencolok disk. */
  weak_perms: boolean;
  /** Backup yang ditemukan langsung di disk ini (mis. dari pemakaian sebelumnya). */
  found: number;
  /** false: nama disk memuat karakter di luar pola aman (mis. tanda kurung), server menolaknya. */
  supported?: boolean;
  /** Folder tempat backup disimpan di lokasi ini (~/... atau /Volumes/<disk>/...). */
  path?: string;
}

export interface LocsResponse {
  active: string;
  locations: BackupLoc[];
}

/** Alasan satu backup masuk daftar hapus (teks dari `lab backup prune --dry-run`) -> kunci i18n; null = teks tak dikenal, tampil apa adanya. */
export function pruneReason(raw: string): { key: "ops.bc.r.keep" | "ops.bc.r.days"; n: number } | null {
  const keep = /^melebihi (\d+) backup terakhir$/.exec(raw);
  if (keep) return { key: "ops.bc.r.keep", n: Number(keep[1]) };
  const days = /^lebih tua dari (\d+) hari$/.exec(raw);
  return days ? { key: "ops.bc.r.days", n: Number(days[1]) } : null;
}

export type Pick = "ok" | "unmounted" | "readonly" | "unsupported";

/** Bisa dipilih? Disk yang dicabut atau tidak bisa ditulis tetap tampil (agar daftar tidak menghilang) tetapi tidak bisa dipilih. */
export function pickable(l: BackupLoc): Pick {
  if (!l.mounted) return "unmounted";
  if (!l.writable) return "readonly";
  if (l.supported === false) return "unsupported";
  return "ok";
}

const FS: Record<string, string> = { exfat: "exFAT", apfs: "APFS", msdos: "FAT", ntfs: "NTFS", hfs: "HFS+" };
export const fsLabel = (fs: string): string => FS[fs] ?? (fs ? fs.toUpperCase() : "");

/** Nama tampilan sebuah id lokasi: internal diterjemahkan, disk memakai namanya (tanpa awalan /Volumes/). */
export function locLabel(id: string, internalLabel: string): string {
  return id === INTERNAL ? internalLabel : id.replace(/^\/Volumes\//, "");
}

export interface RowLoc {
  loc: string;
  available: boolean;
}

/** Baris backup yang bisa dipindahkan ke lokasi aktif: terbaca sekarang dan belum di lokasi aktif. */
export const canMove = (r: RowLoc, active: string): boolean => r.available && r.loc !== active;

/** Lokasi aktif dari daftar; null selama belum termuat. */
export const activeOf = (d: LocsResponse | null | undefined): BackupLoc | null => d?.locations.find((l) => l.active) ?? null;

// ---------------------------------------------------------------- penjelajah isi arsip

export interface LsEntry {
  name: string;
  dir: boolean;
  /** Berkas: ukuran; folder: jumlah ukuran semua isinya. */
  size: number;
  mtime: number;
  /** false: nama memuat karakter yang tidak bisa dibuka/diekstrak. */
  ok: boolean;
}

export interface LsArchive {
  name: string;
  part: string;
  file: string;
  /** Jalur arsip lengkap (~/... atau /Volumes/<disk>/...). */
  path: string;
  loc: string;
  disk: string;
  size: number;
  at: number;
  files: number;
  bytes: number;
}

export interface LsResponse {
  prefix: string;
  entries: LsEntry[];
  truncated: boolean;
  missing: boolean;
  archive: LsArchive;
}

export const joinPath = (prefix: string, name: string): string => (prefix ? `${prefix}/${name}` : name);

/** Remah jalur: [{label, path}] dari akar; akar tidak termasuk. */
export function crumbsOf(prefix: string): { label: string; path: string }[] {
  const parts = prefix ? prefix.split("/") : [];
  return parts.map((label, i) => ({ label, path: parts.slice(0, i + 1).join("/") }));
}

/** Folder tujuan dan jumlah entri dari keluaran `lab backup extract` ("OK: 12 entri diekstrak ke /jalur (berkas asli ...)"). */
export function parseExtract(out: string): { n: number; path: string } | null {
  const m = /OK:\s+(\d+)\s+entri diekstrak ke\s+(.+?)\s+\(berkas asli/.exec(out);
  return m ? { n: Number(m[1]), path: m[2] } : null;
}

/** Jalur dengan awalan rumah dipendekkan ke ~ untuk tampilan. */
export const tildePath = (p: string): string => p.replace(/^\/Users\/[^/]+(?=\/|$)/, "~");
