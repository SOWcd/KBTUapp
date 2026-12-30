// A modal panel (role="dialog" aria-modal) keeps keyboard focus: Tab and Shift+Tab go round inside it, never into
// the page behind it.
// tabindex="-1", hidden and inert are out of the Tab order (a file input, a scrim, a folded part): never the first or the
// last stop. Nothing to stop at (My QR): Tab stays where it is
const FOCUSABLE = ['a[href]', 'button:not(:disabled)', 'input:not(:disabled)', 'textarea:not(:disabled)', 'iframe', '[tabindex]'].map((s) => `${s}:not([tabindex="-1"])`).join(', ');

export function wrapTab(e: KeyboardEvent, panel: HTMLElement | undefined): void {
  if (e.key !== 'Tab' || !panel) return;
  const f = [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((x) => !x.closest('[hidden], [inert]'));
  if (!f.length) { e.preventDefault(); return; }
  const [a, z] = [f[0], f[f.length - 1]], at = document.activeElement;
  if (e.shiftKey && (at === a || at === panel)) { e.preventDefault(); z.focus(); }
  else if (!e.shiftKey && at === z) { e.preventDefault(); a.focus(); }
}
