import { get } from "../../api";
import { usePoll } from "../../ui";
import type { RangeKey } from "../../lib";
import type { NetData } from "./model";

/** Connectivity from /api/netmon, refreshed every 60 seconds (the sample interval of the panel). */
export const useNetmon = (range: RangeKey) => usePoll(() => get<NetData>(`/api/netmon?range=${range}`), 60000, [range]);
