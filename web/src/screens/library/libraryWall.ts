import type { LibWall } from '../../lib/api';

// ponytail: poll every 5 s after a reply. Upgrade both signed-out screens to a server-sent stream.
export function watchWall(key: string, show: (wall: LibWall | null | undefined) => void) {
  let stop = false, timer: ReturnType<typeof setTimeout> | undefined;
  const poll = async () => {
    const request = new AbortController(), timeout = setTimeout(() => request.abort(), 4000);
    let wall: LibWall | null | undefined;
    try {
      const r = await fetch(`/api/library/screen/${encodeURIComponent(key)}`, { signal: request.signal });
      if (r.status === 404) wall = null;
      else if (r.ok) {
        const result: LibWall = await r.json();
        if (Array.isArray(result?.tables)) wall = result;
      }
    } catch { /* a failed poll leaves wall undefined */ }
    finally { clearTimeout(timeout); request.abort(); }
    if (stop) return;
    show(wall);
    timer = setTimeout(poll, 5000);
  };
  void poll();
  return () => { stop = true; clearTimeout(timer); };
}
