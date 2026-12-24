import { useSyncExternalStore } from "react";
import { errText, get, post } from "../../api";
import { hasStarted, isOff, moving } from "./moving";
import type { TunStatus } from "./tunModel";

/** Jeda antar pemeriksaan; objek supaya tes bisa menolkannya. */
export const pace = { ms: 4000, times: 3 };

// Pemeriksaan tetap jalan walau pengguna pindah halaman di panel, jadi keadaannya disimpan di sini, bukan di komponen.
let running: Promise<void> | null = null;
let missed = "";
let watchers = 0;
const subs = new Set<() => void>();
const emit = () => subs.forEach((f) => f());

/** Sedang menyalakan dan memeriksa, dari halaman mana pun dimulainya. */
export const useTurningOn = () =>
  useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => running !== null,
  );

/** Dipasang kartu Status: ikut menunggu pemeriksaan yang masih berjalan, atau menyampaikan kegagalan yang terjadi saat halamannya ditinggalkan. */
export function watchTurnOn(onRunning: (p: Promise<void>) => void, onMissed: (text: string) => void): () => void {
  watchers++;
  if (running) onRunning(running);
  else if (missed) onMissed(missed);
  missed = "";
  return () => {
    watchers--;
  };
}

/** Nyalakan Semua aplikasi sampai tetap menyala. Panggilan kedua selama masih berjalan ikut menunggu yang pertama. */
export function turnOnAll(notAnswering: string): Promise<void> {
  if (running) return running;
  missed = "";
  running = check(notAnswering)
    .catch((e) => {
      if (!watchers) missed = errText(e);
      throw e;
    })
    .finally(() => {
      running = null;
      emit();
    });
  emit();
  return running;
}

/** Layanan di Mac selalu mulai dengan percobaan yang mati sendiri; yang mengonfirmasinya adalah
 *  browser ini, sesudah beberapa kali berhasil membaca panel LEWAT jaringan yang baru. Bila panel tidak terjangkau lagi, tidak ada yang
 *  mengonfirmasi, dan jaringan kembali sendiri. */
async function check(notAnswering: string) {
  await moving(() => post("/api/tun/trial", {}), hasStarted);
  // Satu dua bacaan yang gagal wajar tepat sesudah jaringan berpindah; yang dihitung hanya yang berhasil.
  for (let seen = 0, tries = 0; seen < pace.times; tries++) {
    await new Promise((r) => setTimeout(r, pace.ms));
    let s: TunStatus;
    try {
      s = await get<TunStatus>("/api/tun");
    } catch (e) {
      if (tries >= pace.times * 3) throw e;
      continue;
    }
    seen++;
    if (s.state === "on") return;
    if (s.state !== "trial" || s.answers === false) {
      if (s.state === "trial") await moving(() => post("/api/tun/off", {}), isOff);
      throw new Error(notAnswering);
    }
  }
  await post("/api/tun/keep", {});
}
