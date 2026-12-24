import { get } from "../../api";
import { t } from "../../i18n";
import { NetError } from "../../netError";
import type { EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";
import { tunEngaged, type TunStatus } from "./tunModel";

/** Jeda antar pemeriksaan; objek supaya tes bisa menolkannya. */
export const movePace = { ms: 1500, tries: 40, dead: 20, silent: 3 };

/** Layanan Semua aplikasi berhenti memberi kabar; menunggu lebih lama tidak mengubah apa pun. */
class Silent extends Error {}

/** Aksi yang memindahkan jaringan Mac. Browser di Mac yang sama memutus permintaannya tepat saat rutenya berganti, padahal aksinya tetap selesai
 *  di server. Jadi jawaban yang putus bukan kegagalan: hasilnya dibaca dari keadaan sesudahnya. */
export async function moving(run: () => Promise<unknown>, done: () => Promise<boolean>): Promise<void> {
  try {
    await run();
  } catch (e) {
    if (!(e instanceof NetError)) throw e;
    let dead = 0;
    let silent = 0;
    for (let i = 0; i < movePace.tries && dead < movePace.dead && silent < movePace.silent; i++) {
      await new Promise((r) => setTimeout(r, movePace.ms));
      try {
        if (await done()) return;
        dead = silent = 0;
      } catch (x) {
        if (x instanceof Silent) silent++;
        else dead++;
      }
    }
    throw dead ? e : new Error(t("proxy.notMoved"));
  }
}

const tun = () => get<TunStatus>("/api/tun");

/** Semua aplikasi selesai berpindah; bila sebelumnya menyala, harus tetap menyala dan lewat koneksi `id`. */
async function settled(was: boolean, id?: string) {
  const s = await tun();
  if (s.state === "unknown") throw new Silent();
  if (s.state === "starting") return false;
  return !was || (tunEngaged(s) && (!id || s.source === id));
}

export const isUsing = (id: string, was: boolean) => async () => (await get<EgressStatus>("/api/egress")).active === id && (await settled(was, id));
export const hasPick = (id: string, server: string, was: boolean) => async () => (await get<EgressStatus>("/api/egress")).sources.some((s) => s.id === id && s.pick === server) && (await settled(was));
export const isStrict = (on: boolean, was: boolean) => async () => !!(await get<WarpStatus>("/api/warp")).sysproxy.strict === on && (await settled(was));
export const isOff = async () => !tunEngaged(await tun());
/** Penyiapan ulang selesai, apa pun hasilnya: selama berjalan `lab tun status` menjawab "starting". */
export const isSetUp = async () => {
  const s = await tun();
  if (s.state === "unknown") throw new Silent();
  return s.state !== "starting";
};
export const hasStarted = async () => (await tun()).state !== "starting";
