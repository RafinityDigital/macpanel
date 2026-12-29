import { get } from "../../api";

/** One volume on a physical external disk, from `macpanel sys drive list`. `id` is used to mount/unmount; `disk` = its physical disk (to eject). */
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

/** `images` = mounted disk images (.dmg); they can only be ejected. */
export type DrivesData = { disks: Drive[]; images?: Drive[] };
export type DrivesLoad = { data: DrivesData | null; loading: boolean; error: string; reload: () => void };
export const loadDrives = () => get<DrivesData>("/api/sys/drives");

/** Result of `macpanel sys drive check`: block cannot be forced (Docker/backup running); busy = processes with open files (can be forced). */
export interface DriveCheck {
  ok: boolean;
  block: string[];
  busy: { pid: number; name: string }[];
  warn: string[];
  force_ok: boolean;
}

export const checkDrive = (id: string, eject: boolean) => get<DriveCheck>(`/api/sys/drive/check?id=${encodeURIComponent(id)}${eject ? "&eject=1" : ""}`);

/** The external volume (one that the panel can unmount) for a mount point; null when it is not a physical external disk. */
export function driveVolAt(disks: readonly Drive[], mount: string): { vol: DriveVol; drive: Drive } | null {
  for (const d of disks) for (const v of d.volumes) if (v.mounted && v.mount === mount) return { vol: v, drive: d };
  return null;
}

/** Volumes that are plugged in but not mounted, sorted by name. */
export function unmountedVols(disks: readonly Drive[]): { vol: DriveVol; drive: Drive }[] {
  return disks
    .flatMap((d) => d.volumes.filter((v) => !v.mounted).map((vol) => ({ vol, drive: d })))
    .sort((a, b) => a.vol.name.localeCompare(b.vol.name));
}

/** Unique process names (in order of first appearance), at most `max`; the rest is counted. */
export function procNames(busy: DriveCheck["busy"], max = 6): { names: string[]; more: number } {
  const uniq = [...new Set(busy.map((p) => p.name))];
  return { names: uniq.slice(0, max), more: Math.max(0, uniq.length - max) };
}
