import { useEffect, useRef, useState } from "react";
import { errText, post } from "../../api";
import type { ServiceInfo } from "../../data";
import { useT } from "../../i18n";
import { trackJob } from "../../jobs";
import { useJobActive } from "../manage/busy";

export type Power = "start" | "stop";
export interface PowerNote {
  tone: "ok" | "bad";
  text: string;
}

/** Docker is installed and turned off. A state that is not known, or not known yet, is not "off". */
export const dockerOff = (services: readonly ServiceInfo[] | undefined): boolean => !!services?.some((s) => s.id === "docker" && s.installed && s.state === "stopped");

/** Turns Docker (the Colima VM) on or off as a background job: booting can take 1 to 5 minutes, so it is not bound by the request limit.
 *  `power` is what is going on now, also when another page started it. `reload` reads the new state; until it has, the page still says "starting" and not "off" again. */
export function useDockerPower(setNote: (n: PowerNote | null) => void, reload: () => Promise<void>) {
  const t = useT();
  const jobActive = useJobActive();
  const [sent, setSent] = useState<Power | null>(null);
  const power: Power | null = sent ?? (jobActive(t("dev.docker.start")) ? "start" : jobActive(t("dev.docker.stop")) ? "stop" : null);
  const before = useRef(power);
  const read = useRef(reload);
  read.current = reload;
  useEffect(() => {
    if (before.current && !power) void read.current();
    before.current = power;
  }, [power]);
  const run = async (action: Power) => {
    setNote(null);
    setSent(action);
    try {
      const r = await post<{ job: number }>("/api/docker/power", { action });
      trackJob(r.job, t(action === "start" ? "dev.docker.start" : "dev.docker.stop"), async (j) => {
        await read.current();
        setSent(null);
        setNote(j.status === "ok" ? { tone: "ok", text: t(action === "start" ? "dev.docker.started" : "dev.docker.stopped") } : { tone: "bad", text: t("dev.docker.powerFail") });
      });
    } catch (x) {
      setNote({ tone: "bad", text: errText(x) });
      setSent(null);
    }
  };
  return { power, run };
}
