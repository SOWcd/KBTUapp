<script lang="ts">
  // An organisation's list has data about me: one card per list, Yes / No / Not me (server logic/claims.py). Only a yes
  // saves, and only what the card shows. The card leaves with the tap and comes back if the answer didn't get through.
  import { api } from '../../lib/api';
  import { ApiErr } from '../../lib/api/errors';
  import type { Claim, Me } from '../../lib/api/types';
  import { lw } from '../../lib/i18n/claims';
  import { t } from '../../lib/i18n/index.svelte';
  import { schoolShort } from '../../lib/short';
  import { loadMe, session } from '../../lib/state/session.svelte';
  import { say } from '../../lib/state/ui.svelte';
  import { haptic } from '../../lib/tg';
  import Button from '../../ui/Button.svelte';
  import Card from '../../ui/Card.svelte';

  let { me, claims }: { me: Me; claims: Claim[] } = $props();
  let gone = $state<number[]>([]);
  const left = $derived(claims.filter((c) => !gone.includes(c.id)));

  const line = (next: string, now: string | null | undefined) => (now ? lw('instead', { next, now }) : next);
  function facts(c: Claim): string[] {
    const s = me.student, year = (n: number) => t('person.course', { n });
    return [c.phone && line(c.phone, s?.phone), c.school && line(schoolShort(c.school), s?.school && schoolShort(s.school)),
      c.course && line(year(c.course), s?.course ? year(s.course) : null)].filter((x): x is string => !!x);
  }

  async function answer(c: Claim, how: 'yes' | 'no' | 'not_me') {
    haptic.tap();
    gone.push(c.id);
    try {
      const got = await api.answerClaim(c.id, how, (['course', 'phone', 'school'] as const).filter((k) => c[k])); // sorted, as the server compares
      if (session.me?.id === me.id) session.me = { ...session.me, ...got };
      if (how === 'yes') { haptic.ok(); say(lw('saved'), 'sparkles_3d'); }
    } catch (e) {
      if (e instanceof ApiErr && e.code === 'not_found') return; // answered on another device
      gone = gone.filter((id) => id !== c.id);
      haptic.error(); say(t('common.error'), 'warning_3d');
      if (e instanceof ApiErr) void loadMe(true); // the profile changed under the card: shown afresh
    }
  }
</script>

{#each left as c (c.id)}
  <div class="claim" data-claim>
    <Card>
      <h2>{lw('title')}</h2>
      <p>{lw('text', { org: c.org })}</p>
      <ul>{#each facts(c) as f (f)}<li>{f}</li>{/each}</ul>
      <p class="note">{lw('note')}</p>
      <div class="acts">
        <Button kind="primary" onclick={() => answer(c, 'yes')}>{lw('yes')}</Button>
        <Button kind="gray" onclick={() => answer(c, 'no')}>{lw('no')}</Button>
        <Button kind="gray" onclick={() => answer(c, 'not_me')}>{lw('notMe')}</Button>
      </div>
    </Card>
  </div>
{/each}

<style>
  .claim + .claim { margin-top: var(--s-4); }
  h2 { margin: 0 0 var(--s-1); font: 600 var(--fs-row)/1.25 var(--font-text); }
  p { margin: 0; font: 450 var(--fs-body)/1.35 var(--font-text); color: var(--text-2); overflow-wrap: anywhere; text-wrap: pretty; }
  ul { margin: var(--s-3) 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: var(--s-1); }
  li { font: 600 var(--fs-body)/1.3 var(--font-text); overflow-wrap: anywhere; }
  .note { font-size: var(--fs-sub); color: var(--text-3); }
  .acts { display: flex; flex-wrap: wrap; gap: var(--s-2); margin-top: var(--s-4); }
  .acts :global(.btn) { flex: 1 1 auto; }
</style>
