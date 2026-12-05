// The first-day review's three visual fixes, each in up to three variants for the owner to pick from: the tab bar's
// labels (ui/Nav), the Afisha's hero height and its top row with the search and the map (screens/afisha/List).
// ?ux=a|b|c sets all three, ?tabs= / ?hero= / ?top= one each; no word in the link is "a". CSS reads html[data-ux-*].
// shortcut: a link switch, not a setting; once he picks, delete this file and the two losing variants
type V = 'a' | 'b' | 'c';
const q = new URLSearchParams(typeof location === 'undefined' ? '' : location.search);
const pick = (k: string): V => { const v = q.get(k) ?? q.get('ux'); return v === 'b' || v === 'c' ? v : 'a'; };
export const ux = { hero: pick('hero'), top: pick('top') }; // tab labels removed (owner Dec 5: looked terrible)
if (typeof document !== 'undefined') Object.assign(document.documentElement.dataset, { uxHero: ux.hero, uxTop: ux.top });
