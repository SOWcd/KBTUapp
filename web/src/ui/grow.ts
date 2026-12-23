/** A textarea as tall as what's typed (up to `max` px, then it scrolls): `use:grow` or `use:grow={132}`. */
export function grow(el: HTMLTextAreaElement, max = Infinity): void {
  // hidden or detached it measures 0: left at auto, never locked at 0 px
  const fit = () => { el.style.height = 'auto'; if (el.scrollHeight) el.style.height = Math.min(el.scrollHeight, max) + 'px'; };
  // bind:value clearing the field after a send fires no input event, so a set value refits too (else it stays two lines tall)
  const own = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!;
  Object.defineProperty(el, 'value', { configurable: true, get: () => own.get!.call(el), set: (v: string) => { own.set!.call(el, v); fit(); } });
  fit();
  el.addEventListener('input', fit);
}
