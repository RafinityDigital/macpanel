import { get } from "../../api";

/** Satu volume di disk eksternal fisik, dari `lab sys drive list`. `id` dipakai untuk pasang/lepas; `disk` = disk fisiknya (untuk keluarkan). */
export interface DriveVol {
  id: string;
  disk: string;
  name: string;
  size: number;
  fs: string;
  fs_type: string;
  mounted: boolean;
  mount: string;
  locked: boolean;
  mountable: boolean;
}

export interface Drive {
  id: string;
  name: string;
  size: number;
  bus: string;
  ejectable: boolean;
  image?: boolean;
  volumes: DriveVol[];
}

/** `images` = disk image (.dmg) yang terpasang; hanya bisa dikeluarkan. */
export type DrivesData = { disks: Drive[]; images?: Drive[] };
export type DrivesLoad = { data: DrivesData | null; loading: boolean; error: string; reload: () => void };
export const loadDrives = () => get<DrivesData>("/api/sys/drives");

/** Hasil `lab sys drive check`: block tidak bisa dipaksa (Docker/backup berjalan); busy = proses yang membuka file (bisa dipaksa). */
export interface DriveCheck {
  ok: boolean;
  block: string[];
  busy: { pid: number; name: string }[];
  warn: string[];
  force_ok: boolean;
}

export const checkDrive = (id: string, eject: boolean) => get<DriveCheck>(`/api/sys/drive/check?id=${encodeURIComponent(id)}${eject ? "&eject=1" : ""}`);

/** Volume eksternal (yang bisa dilepas dari panel) untuk sebuah titik pasang; null bila bukan disk eksternal fisik. */
export function driveVolAt(disks: readonly Drive[], mount: string): { vol: DriveVol; drive: Drive } | null {
  for (const d of disks) for (const v of d.volumes) if (v.mounted && v.mount === mount) return { vol: v, drive: d };
  return null;
}

/** Volume yang tercolok tetapi belum terpasang, urut nama. */
export function unmountedVols(disks: readonly Drive[]): { vol: DriveVol; drive: Drive }[] {
  return disks
    .flatMap((d) => d.volumes.filter((v) => !v.mounted).map((vol) => ({ vol, drive: d })))
    .sort((a, b) => a.vol.name.localeCompare(b.vol.name));
}

/** Nama proses unik (urutan pertama muncul), paling banyak `max`; sisanya dihitung. */
export function procNames(busy: DriveCheck["busy"], max = 6): { names: string[]; more: number } {
  const uniq = [...new Set(busy.map((p) => p.name))];
  return { names: uniq.slice(0, max), more: Math.max(0, uniq.length - max) };
}
