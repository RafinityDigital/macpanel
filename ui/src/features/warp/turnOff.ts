import { post } from "../../api";
import type { WarpStatus } from "./model";
import { tunEngaged, type TunStatus } from "./tunModel";

/** Satu sakelar, satu arti: mati berarti semua cakupan mati. Yang menjangkau semua aplikasi dimatikan lebih dulu; nyala ulang otomatis yang masih ditunggu penjaga ikut dibatalkan. */
export async function turnOff(w: WarpStatus, tun: TunStatus | null) {
  if (tunEngaged(tun)) await post("/api/tun/off", {});
  if (w.sysproxy.enabled || w.sysproxy.auto_off) await post("/api/warp/sysproxy", { enabled: false });
}
