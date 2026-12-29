import { get } from "../../api";
import { t } from "../../i18n";
import { NetError } from "../../netError";
import type { EgressStatus } from "./egressModel";
import type { WarpStatus } from "./model";
import { tunEngaged, type TunStatus } from "./tunModel";

/** The pause between checks; an object so that tests can set it to zero. */
export const movePace = { ms: 1500, tries: 40, dead: 20, silent: 3 };

/** The All apps service stopped reporting; waiting longer changes nothing. */
class Silent extends Error {}

/** An action that moves the network of the Mac. A browser on the same Mac breaks off its request at the moment the routes change, although the action still
 *  completes on the server. So a broken response is not a failure: the result is read from the state afterwards. */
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

/** All apps has finished moving; if it was on before, it must still be on and go through the connection `id`. */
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
/** Setting up again has finished, whatever the result: while it runs, `macpanel tun status` answers "starting". */
export const isSetUp = async () => {
  const s = await tun();
  if (s.state === "unknown") throw new Silent();
  return s.state !== "starting";
};
export const hasStarted = async () => (await tun()).state !== "starting";
