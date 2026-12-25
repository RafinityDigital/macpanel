import { get } from "../../api";
import { usePoll } from "../../ui";
import type { RangeKey } from "../../lib";
import type { HwData } from "./model";

/** Hardware from /api/hw, refreshed every 30 seconds (same as the sample interval of the panel). */
export const useHw = (range: RangeKey) => usePoll(() => get<HwData>(`/api/hw?range=${range}`), 30000, [range]);
