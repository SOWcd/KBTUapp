// The Afisha's first screen redone in three looks for the owner to pick from (screens/afisha/First.svelte, a lazy
// chunk): ?ux=a the marquee, ?ux=b the ticket under the week, ?ux=c the bento. No ?ux: the screen as it ships.
// shortcut: a link switch, not a setting; once he picks, the winner moves into List.svelte and this file goes
const v = typeof location === 'undefined' ? null : new URLSearchParams(location.search).get('ux');
export const ux = v === 'a' || v === 'b' || v === 'c' ? v : null;
