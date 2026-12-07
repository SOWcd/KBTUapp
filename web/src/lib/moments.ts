// The launch's moments, one at a time (onboarding plan): a sheet or a celebration that isn't the answer to a
// tap waits until nothing is open, with a beat between two; taps and deep links never queue. A moment may return a
// promise (a chunk to fetch, a call): the next one waits for it, so two never land on top of each other.
// A launch has a budget (`cap`: the first-day review met an award, the home-screen offer and a promo in ten seconds):
// once that many have shown, the rest are dropped unshown, so each must mark itself seen only when it shows and it
// comes on a later launch. `must`: about the person's own doings (a deleted comment, a guest list's spot), shown
// whatever the budget, and counted in it. A moment showed if it opened something (`opened` moved) or resolved to true.
// ponytail: FIFO with a poll; a priority field if a second launch moment ever needs to jump the line
export function queue(busy: () => boolean, gap = 600, poll = 800, cap: () => number = () => Infinity, opened: () => number = () => 0): (show: () => unknown, must?: boolean) => void {
  const q: { show: () => unknown; must: boolean }[] = [];
  let timer: ReturnType<typeof setTimeout> | undefined, running = false, shown = 0;
  const pump = (): void => {
    clearTimeout(timer);
    if (running || !q.length) return;
    timer = setTimeout(() => {
      if (busy()) { pump(); return; }
      const m = q.shift()!;
      if (!m.must && shown >= cap()) { pump(); return; }
      running = true;
      const was = opened();
      Promise.resolve().then(m.show).then((r) => { if (r === true || opened() !== was) shown++; }, () => {}).finally(() => { running = false; pump(); });
    }, busy() ? poll : gap);
  };
  return (show, must = false) => { q.push({ show, must }); pump(); };
}
