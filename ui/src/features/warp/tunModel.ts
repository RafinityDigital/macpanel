// Pure model (no React) for the "All apps" coverage (TUN). Tested in tunModel.test.ts.

export type TunState = "absent" | "off" | "starting" | "trial" | "on" | "held" | "waiting" | "failed" | "unknown";

/** `macpanel tun status`. When it is not installed, only the first three fields are there. */
export interface TunStatus {
  installed: boolean;
  state: TunState;
  /** Length of the trial in seconds; enforced by the root service, here only for display. */
  trial: number;
  /** Reason code (err.tun.<code>), or "stopped" / "timeout", which are not problems. */
  reason?: string;
  strict?: boolean;
  /** UDP goes through the connection too. false = refused, because the connection was not proven to carry it. */
  udp?: boolean;
  /** The connection in use answered in the last test. */
  answers?: boolean;
  left?: number;
  changed?: string;
  /** What failed is the mode that had been kept, not a trial. */
  kept?: boolean;
  /** Id of the connection in use. */
  source?: string | null;
  outdated?: boolean;
  loaded?: boolean;
  folder?: string;
}

/** The traffic of all apps goes through the connection now, or is held. */
export const tunActive = (s?: TunStatus | null) => !!s && ["starting", "trial", "on", "held"].includes(s.state);
/** Still on from the user's point of view, including paused or not reporting: the switch must be able to turn it off. */
export const tunEngaged = (s?: TunStatus | null) => tunActive(s) || s?.state === "waiting" || s?.state === "unknown";
export const needsSetup = (s: TunStatus) => !s.installed || !!s.outdated || s.loaded === false;
/** A reason the user needs to read; turned off by the user and a trial that ran out of time have sentences of their own. */
export const problem = (s: TunStatus) => (s.reason && !["stopped", "timeout"].includes(s.reason) ? s.reason : "");
/** The result of the last trial still needs to be seen, so the choice stays on "All apps" even though it is off. */
export const lastWord = (s?: TunStatus | null) => !!s && (s.state === "failed" || (s.state === "off" && !!s.reason && s.reason !== "stopped"));

/** 161 -> "2:41". */
export const clock = (s: number) => `${Math.floor(Math.max(0, s) / 60)}:${String(Math.max(0, Math.floor(s)) % 60).padStart(2, "0")}`;

export const SCRIPT = "~/macpanel-tun.sh";
export const SETUP = [`macpanel tun script install > ${SCRIPT}`, `less ${SCRIPT}`, `sudo /bin/bash ${SCRIPT}`] as const;
