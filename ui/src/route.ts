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
