import { post } from "../../api";
import type { WarpStatus } from "./model";
import { isOff, moving } from "./moving";
import { tunEngaged, type TunStatus } from "./tunModel";

/** One switch, one meaning: off means every coverage is off. The one that reaches all apps is turned off first; an automatic switch-on that the guard is still
 *  waiting for is canceled too. */
export async function turnOff(w: WarpStatus, tun: TunStatus | null) {
  if (tunEngaged(tun)) await moving(() => post("/api/tun/off", {}), isOff);
  if (w.sysproxy.enabled || w.sysproxy.auto_off) await post("/api/warp/sysproxy", { enabled: false });
}
