/** Keeps what is being read where it is while the rows above it change height, come or go (Safari has no scroll
 *  anchoring). Called before the change with the rows that stay; the answer, called after it, puts the text back. */
export function steady(scroller: HTMLElement, attr: string, stays: Set<string>): () => void {
  const top = scroller.getBoundingClientRect().top;
  for (const el of scroller.querySelectorAll<HTMLElement>(`[${attr}]`)) {
    const box = el.getBoundingClientRect();
    if (box.bottom <= top || !stays.has(el.getAttribute(attr)!)) continue;
    return () => {
      const moved = el.isConnected ? el.getBoundingClientRect().top - box.top : 0;
      if (Math.abs(moved) > 1) scroller.scrollTop += moved;
    };
  }
  return () => {};
}
