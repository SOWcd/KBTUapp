// The deployment's brand, fixed at build time: `BRAND=<id> npm run build` reads brands/<id>/brand.json (vite.config.ts
// `brand`). KBTU's own build has none: __BRAND__ is null there, and every branded branch folds away at build.
export type Brand = {
  name: string;   // the app's name: "KBTU App" in every string becomes it
  short: string;  // the organisation's short name: a bare "KBTU" becomes it
  mark: string;   // the mark: one filled path in KbtuMark's 28x24 box
  accent: string; accent2: string; accentText: { dark: string; light: string }; // six-digit hex
};
export const BRAND: Brand | null = __BRAND__;
export const APP_NAME = BRAND?.name ?? 'KBTU App';

/** A UI string in a brand's words: the app's name, then the university's wherever it stands alone (@KBTUevents stays). */
export const rebrand = (s: string, b: Pick<Brand, 'name' | 'short'>): string =>
  s.replace(/KBTU[ \u00a0]App/g, b.name).replace(/\bKBTU\b|[\u041a\u049a]\u0411\u0422\u0423/g, b.short);
