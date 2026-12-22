/** A name's two letters, for an avatar or a club's mark: whole characters (an emoji, not half of one). */
export const initials = (name: string) => name.trim().split(/\s+/).slice(0, 2).map((w) => Array.from(w)[0] ?? '').join('').toUpperCase();
