/** Tidies up a domain field: a pasted full URL becomes just the host name (without scheme, path, port or trailing dot), in lower case. */
export function normalizeHost(raw: string): string {
  let h = raw.trim().toLowerCase();
  h = h.replace(/^[a-z][a-z0-9+.-]*:\/\//, "");
  h = h.replace(/^[^@/]*@/, "");
  h = h.split(/[/?#]/)[0];
  h = h.replace(/:\d+$/, "");
  return h.replace(/\.+$/, "").trim();
}

export function normalizeHosts(text: string): string[] {
  return text.split("\n").map(normalizeHost).filter(Boolean);
}
