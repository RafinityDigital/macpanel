import { get, post } from "../../api";
import type { TunStatus } from "./tunModel";

/** Jeda antar pemeriksaan; objek supaya tes bisa menolkannya. */
export const pace = { ms: 4000, times: 3 };

/** Nyalakan Semua aplikasi sampai tetap menyala. Layanan di Mac selalu mulai dengan percobaan yang mati sendiri; yang mengonfirmasinya adalah
 *  browser ini, sesudah beberapa kali berhasil membaca panel LEWAT jaringan yang baru. Bila panel tidak terjangkau lagi, tidak ada yang
 *  mengonfirmasi, dan jaringan kembali sendiri. */
export async function turnOnAll(notAnswering: string) {
  await post("/api/tun/trial", {});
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
      if (s.state === "trial") await post("/api/tun/off", {});
      throw new Error(notAnswering);
    }
  }
  await post("/api/tun/keep", {});
}
