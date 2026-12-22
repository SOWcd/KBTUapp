/** Asks after `ms` and hands back only the answer that is still wanted: the returned cleanup (an `$effect`'s return)
 *  cancels the wait and drops a reply that lands after it, so a slow older search never overwrites a newer one. */
export function later<T>(ms: number, ask: () => Promise<T>, set: (v: T) => void, fail?: () => void): () => void {
  let live = true;
  const id = setTimeout(() => ask().then((v) => { if (live) set(v); }, () => { if (live) fail?.(); }), ms);
  return () => { live = false; clearTimeout(id); };
}
