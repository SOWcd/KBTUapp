import type { CvDraft } from './cv';

// Drafts belong to one profile and stay in app memory.
export const cvDrafts = $state<{ current: { owner: number; draft: CvDraft } | null }>({ current: null });
