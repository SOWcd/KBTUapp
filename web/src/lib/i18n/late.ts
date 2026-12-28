// Words of screens a tap opens, put here in all three languages by the chunks that show them (tools/late-words.ts, the
// production build). A module of its own with no imports, so it is ready before any of them runs.
import type { Lang } from './index.svelte';
import type { Dict } from './ru';

export const LATE: Record<Lang, Partial<Dict>> = { ru: {}, kk: {}, en: {} };
