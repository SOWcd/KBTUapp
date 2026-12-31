// The same hint as index.html's early data requests; it never authorizes a session.
export function hasWebSession(): boolean {
  try { return !!localStorage.getItem('kb-open'); } catch { return false; }
}

let app: Promise<typeof import('../App.svelte')> | undefined;
export const loadApp = () => app ??= import('../App.svelte').catch((e) => { app = undefined; throw e; });
