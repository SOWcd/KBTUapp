/** The screen job imports this only inside its lazy screen, never from data.svelte.ts or App.svelte. */
export const loadSolver = () => import('./solver');
export type { Group, Meeting, SearchResult, Subject } from './solver';
