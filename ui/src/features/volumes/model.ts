export interface Volume {
  name: string;
  mount: string;
  device: string;
  fs: string;
  kind: "internal" | "external" | "network" | "image";
  bus: string;
  ssd: boolean | null;
  removable: boolean;
  readonly: boolean;
  smart?: string;
  total: number;
  free: number;
  used: number;
}

/** Percent used 0-100, rounded; 0 when the size is unknown. */
export function usedPct(v: Pick<Volume, "total" | "used">): number {
  if (!(v.total > 0)) return 0;
  return Math.min(100, Math.max(0, Math.round((v.used / v.total) * 100)));
}

/** Status tone: not just a color, the card also writes the text. */
export function fullness(pct: number): "ok" | "warn" | "bad" {
  return pct >= 95 ? "bad" : pct >= 85 ? "warn" : "ok";
}

export const KIND_KEY: Record<Volume["kind"], string> = {
  internal: "vol.kind.internal",
  external: "vol.kind.external",
  network: "vol.kind.network",
  image: "vol.kind.image",
};

/** History of one extra disk from /api/metrics (`vols`). `mounted` false = the disk was disconnected but its history is still there. */
export interface VolHistory {
  mount: string;
  name: string;
  kind: string;
  points: [number, number][];
  last_t: number;
  total: number;
  used: number;
  mounted: boolean;
}

/** Text key for the SMART status of a disk. USB disks are usually "Not Supported": macOS does not pass SMART (including temperature) through USB. */
export function smartKey(smart: string | null | undefined): "vol.smart.ok" | "vol.smart.bad" | "vol.smart.none" | "vol.smart.unknown" {
  if (smart === "Verified") return "vol.smart.ok";
  if (smart === "Failing") return "vol.smart.bad";
  if (smart === "Not Supported") return "vol.smart.none";
  return "vol.smart.unknown";
}

/** Change in usage over the range, in percentage points (end - start); null with fewer than 2 points. */
export function usageDelta(points: readonly [number, number][]): number | null {
  if (points.length < 2) return null;
  return Math.round((points[points.length - 1][1] - points[0][1]) * 10) / 10;
}
