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

/** Backup utuh selalu punya SHA256SUMS (ditulis paling akhir). Tanpanya: salinan yang terputus karena disk dicabut atau Mac mati di tengah menyalin. Cermin `incomplete()` di backuploc.py. */
export const isWhole = (r: { files: string[] }): boolean => r.files.includes("SHA256SUMS");

/** Arsip .env dan kata sandi, terenkripsi. Hanya ada bila kunci publik age sudah diatur. */
export const SECRETS = "secrets.tar.gz.age";
/** The Secrets in backups card on the Backups page, and its address. */
export const SECRETS_ID = "bk-rahasia";
export const SECRETS_URL = "#/backup/rahasia";

/** GET /api/backups/secrets. `key` is shortened; empty = not set. `ok`: the stored key is intact. `installed`: the age program is on this Mac. */
export interface SecretsState { key: string; ok: boolean; installed: boolean }
export type SecretsMode = "off" | "broken" | "noage" | "on";
/** Only "on" means the next backup includes the secrets. */
export const secretsMode = (s: SecretsState): SecretsMode => (!s.key ? "off" : !s.ok ? "broken" : !s.installed ? "noage" : "on");
/** Berkas yang ditulis cli/backup.sh -> isinya dalam kata yang dikenal pengguna. Berawalan "ops." = kunci i18n, selain itu nama produk. */
const MAIN: Record<string, string> = {
  "postgres-all.sql.gz": "PostgreSQL",
  "mysql-all.sql.gz": "MySQL",
  "mariadb-all.sql.gz": "MariaDB",
  "developer.tar.gz": "ops.bk.part.sites",
  [SECRETS]: "ops.bk.part.secrets",
};
const MORE: Record<string, string> = {
  "config.tar.gz": "ops.bk.part.config",
  "panel.db": "ops.bk.part.panel",
  "dotfiles.tar.gz": "ops.bk.part.dot",
  "ssh-public-keys.tar.gz": "ops.bk.part.ssh",
};
/** Berkas pemeriksa dan daftar isi: bukan sesuatu yang dipulihkan pengguna. */
const META = new Set(["SHA256SUMS", "manifest.json"]);
const DOCKER_DUMP = /^docker-.+\.sql\.gz$/;
type Tr = (k: string, v?: Record<string, string | number>) => string;

/** Isi satu backup untuk dibaca orang: `main` yang dicari saat butuh backup, `more` sisanya. Berkas yang tidak dikenal masuk `main` dengan namanya, tidak disembunyikan. */
export function backupParts(files: readonly string[], t: Tr): { main: string[]; more: string[] } {
  const pick = (m: Record<string, string>) => Object.entries(m).filter(([f]) => files.includes(f)).map(([, v]) => (v.startsWith("ops.") ? t(v) : v));
  const docker = files.filter((f) => DOCKER_DUMP.test(f)).length;
  const rest = files.filter((f) => !(f in MAIN) && !(f in MORE) && !META.has(f) && !DOCKER_DUMP.test(f));
  return { main: [...pick(MAIN), ...(docker ? [t("ops.bk.part.docker", { n: docker })] : []), ...rest], more: pick(MORE) };
}

/** Satu kalimat untuk kolom Isi; `full` untuk tooltip dan pencarian. */
export function partsText(files: readonly string[], t: Tr): { short: string; full: string } {
  const { main, more } = backupParts(files, t);
  const full = [...main, ...more].join(", ");
  return { short: main.length && more.length > 1 ? [...main, t("ops.bk.part.more", { n: more.length })].join(", ") : full, full };
}

/**
 * The row that stays: the newest complete backup that can be read now, or simply the newest one when none is complete. Names are timestamps, so they sort by age.
 * With a copy on two disks the one in the active location stays, and the other one may go.
 */
export function keptRow<R extends { name: string; loc: string; available: boolean; files: string[] }>(rows: readonly R[], activeId: string): R | undefined {
  const here = rows.filter((r) => r.available);
  const whole = here.filter(isWhole);
  const pool = whole.length ? whole : here;
  const newest = pool.reduce((a, r) => (r.name > a ? r.name : a), "");
  const same = pool.filter((r) => r.name === newest);
  return same.find((r) => r.loc === activeId) ?? same[0];
}

/** Another copy of the same backup that can be read now. */
export const copyOf = <R extends { name: string; loc: string; available: boolean }>(rows: readonly R[], r: R): R | undefined =>
  rows.find((x) => x.available && x.name === r.name && x.loc !== r.loc);

export interface HealthRow {
  name: string;
  at: number;
  loc: string;
  files: string[];
  available: boolean;
  /** Mesin database yang tidak ikut (pgsql, mysql, mariadb); kosong atau tidak ada = lengkap. */
  skipped?: string[];
}

/**
 * Kapan backup terakhir? Hanya yang utuh dihitung. `last` boleh di disk yang sedang dicabut; `readable` yang bisa dibaca sekarang.
 * `late`: lewat lebih dari sehari dari jadwalnya. Kelonggaran sehari karena Mac yang tidur menunda backup sampai bangun.
 */
export function backupHealth<R extends HealthRow>(rows: readonly R[], cfg: { enabled: boolean; every_days: number } | null, now = Date.now() / 1000): { last: R | null; readable: R | null; late: boolean } {
  const whole = rows.filter(isWhole).sort((a, b) => b.at - a.at);
  const last = whole[0] ?? null;
  return { last, readable: whole.find((r) => r.available) ?? null, late: !!cfg?.enabled && !!last && now - last.at > (cfg.every_days + 1) * 86400 };
}

/** Alasan satu backup masuk daftar hapus (teks dari `lab backup prune --dry-run`) -> kunci i18n; null = teks tak dikenal, tampil apa adanya. */
export function pruneReason(raw: string): { key: "ops.bc.r.keep" | "ops.bc.r.days" | "ops.bc.r.partial"; n: number } | null {
  if (raw === "salinan yang terputus") return { key: "ops.bc.r.partial", n: 0 };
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

/** A backup that can be moved to the active location: readable now, and no copy of it there yet. */
export const canMove = <R extends RowLoc & { name: string }>(r: R, active: string, rows: readonly R[]): boolean =>
  r.available && r.loc !== active && !rows.some((x) => x.name === r.name && x.loc === active);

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
