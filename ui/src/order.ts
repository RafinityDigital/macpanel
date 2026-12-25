/**
 * The order of requests for one data source. A slow response can arrive after a newer one; the old one must not overwrite it.
 * What is compared is the response that is ALREADY shown, not the last request: a server that is always slower than the polling interval still shows data.
 */
export interface Order {
  /** A number for a new request. */
  next: () => number;
  /** May the result of this request be used? An accepted one makes everything older invalid. */
  take: (n: number) => boolean;
  /** Whether this is the latest request. */
  last: (n: number) => boolean;
  /** The source has changed (site, range, engine): every response still on its way no longer applies. */
  drop: () => void;
}

export function newOrder(): Order {
  let sent = 0;
  let shown = 0;
  return {
    next: () => ++sent,
    take: (n) => {
      if (n <= shown) return false;
      shown = n;
      return true;
    },
    last: (n) => n === sent,
    drop: () => {
      shown = sent;
    },
  };
}
