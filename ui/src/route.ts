// Changes the tab on the same page through the hash, without scrolling to the top or moving the focus (left/right arrows in the tab row keep working).
let quiet = 0; // a counter, not a flag: two quick taps produce two hashchange events

export function goTab(hash: string) {
  if (location.hash === hash) return;
  quiet++;
  location.hash = hash;
}

/** Read once per hashchange by App: true = a tab change, not a page change. */
export function takeQuiet(): boolean {
  if (quiet === 0) return false;
  quiet--;
  return true;
}

// Sections that have moved. Old links (bookmarks, alerts already sent) still reach their content.
const MOVED: Record<string, string> = {
  "#/sistem/docker": "#/docker",
  "#/sistem/uninstall": "#/pengaturan/uninstall",
  "#/sistem/disk/swap": "#/sistem/memori/swap",
  "#/sistem/proxy/dns": "#/sistem/dns/terenkripsi",
};

/** Replaces an old address with the new one without adding history, so the Back button does not go in circles here. */
export function followMoved() {
  const to = MOVED[location.hash.replace(/\/$/, "")];
  if (to) history.replaceState(history.state, "", to);
}

// ---------- asking before a page is left ----------
// The address has already changed when the page hears about it, whether by a link, the search or the Back button. So it is put back first, then the page asks,
// and only after that the jump is made again. Every entry in the history of this tab carries its place, which tells how far a jump went and in which direction.
type Ask = (leave: () => void) => void;
let ask: Ask | null = null;
let place = 0;
let returning = false; // the address is being put back

const placeNow = () => (history.state as { place?: number } | null)?.place;
const mark = (n: number) => history.replaceState({ ...history.state, place: n }, "");

/** While this is held, leaving the page calls `f` instead. Returns the function that lets go. */
export function holdPage(f: Ask): () => void {
  ask = f;
  return () => {
    if (ask === f) ask = null;
  };
}

if (typeof window !== "undefined" && typeof history !== "undefined") {
  place = placeNow() ?? 0;
  mark(place);
  // Registered when the panel loads, and for the capture phase: nobody else hears of a change that is taken back.
  addEventListener("hashchange", (e) => {
    if (returning) {
      returning = false;
      e.stopImmediatePropagation();
      return;
    }
    const to = placeNow();
    const by = to === undefined ? 1 : to - place;
    if (to === undefined) mark(place + 1);
    if (!ask || by === 0) {
      place += by;
      return;
    }
    e.stopImmediatePropagation();
    returning = true;
    history.go(-by);
    ask(() => {
      ask = null;
      history.go(by);
    });
  }, true);
}
