<script lang="ts">
  import { onMount } from 'svelte';
  import { ApiErr } from '../../lib/api';
  import { chess, type ChessChallenges } from '../../lib/api/chess';
  import { chessError, clockLabel, confirmChessConsent, matchView, openChessGame } from '../../lib/games/chess';
  import { chessSound } from '../../lib/games/chessSound';
  import { cw } from '../../lib/i18n/chess';
  import { warm } from '../../lib/state/openers';
  import { session } from '../../lib/state/session.svelte';
  import { say } from '../../lib/state/ui.svelte';
  import { haptic, on } from '../../lib/tg';
  import Avatar from '../../ui/Avatar.svelte';

  let inbox = $state.raw<ChessChallenges>();
  const invite = $derived(inbox?.invites[0]);
  let busy = $state(false);
  let sending = false;
  let available = false;
  let reading = false;
  let owner: number | undefined;
  let revision = 0;
  const current = () => available && owner === session.me?.id && !session.banned && !session.revoked;

  function receive(next: ChessChallenges) {
    if (next.invites.length && !inbox?.invites.length) warm(matchView);
    inbox = next;
    if (session.me) session.me.chessInvites = next.invites.length;
  }

  async function refresh() {
    if (!current() || sending || reading || document.hidden) return;
    const seen = revision;
    reading = true;
    try {
      const next = await chess.challenges();
      if (current() && !sending && seen === revision) receive(next);
    } catch (error) {
      if (current() && error instanceof ApiErr && error.code === 'need_student') {
        available = false;
        inbox = undefined;
        if (session.me) session.me.chessInvites = 0;
      }
    } finally { reading = false; }
  }

  onMount(() => {
    const student = session.me?.student;
    if (!student || student.manual || student.studentId.startsWith('staff') || student.consent === 'staff') return;
    owner = session.me?.id;
    available = true;
    void refresh();
    const timer = setInterval(() => void refresh(), 3500);
    const visible = () => void refresh();
    document.addEventListener('visibilitychange', visible);
    const off = on('activated', visible);
    return () => {
      available = false;
      clearInterval(timer);
      off();
      document.removeEventListener('visibilitychange', visible);
    };
  });

  async function answer(action: 'accept' | 'decline') {
    const before = inbox, id = invite?.id;
    if (!before || !id || sending || !current()) return;
    sending = busy = true;
    revision++;
    haptic.tap();
    if (action === 'accept') chessSound.unlock();
    try {
      if (action === 'accept' && !before.enrolled) {
        if (!(await confirmChessConsent(before.consent, current))) return;
        receive({ ...before, enrolled: true });
      }
      const next = await chess.answer(id, action);
      if (!current()) return;
      receive({ invites: next.invites.filter((i) => i.incoming), enrolled: next.enrolled, consent: next.consent });
      if (action === 'accept' && next.active) openChessGame(next.active);
    } catch (error) {
      if (current()) {
        if (error instanceof ApiErr && error.code === 'not_found') {
          receive({ ...before, invites: before.invites.filter((i) => i.id !== id) });
        }
        haptic.error();
        say(chessError(error), 'warning_3d');
      }
    } finally { sending = busy = false; }
  }
</script>

{#if invite && current()}
  {#key invite.id}
    <section class="invite" aria-label={cw('invites')}>
      <div class="sender">
        <Avatar person={invite.person} size={38} tappable={false} />
        <div aria-live="polite">
          <span>{cw('title')} · {clockLabel(invite.control)}</span>
          <strong>{cw('inviteReceived', { name: invite.person.name })}</strong>
        </div>
      </div>
      <div class="actions">
        <button type="button" class="decline" disabled={busy} onclick={() => void answer('decline')}>{cw('decline')}</button>
        <button type="button" class="accept" disabled={busy} onclick={() => void answer('accept')}>{cw('accept')}</button>
      </div>
    </section>
  {/key}
{/if}

<style>
  .invite {
    position: fixed; inset-inline: var(--gutter); top: max(var(--page-top), calc(var(--top) + var(--s-2)));
    z-index: calc(var(--z-toast) + 1);
    max-width: 408px; margin-inline: auto; padding: var(--s-3); border-radius: var(--r-group);
    display: grid; gap: var(--s-3); background: var(--surface-solid); box-shadow: var(--elev-3);
    animation: invitation-in var(--t-spring) var(--ease-bounce) both;
  }
  .sender { display: flex; align-items: center; min-width: 0; gap: var(--s-3); }
  .sender div { min-width: 0; display: grid; gap: 3px; }
  .sender span { color: var(--text-2); font: var(--type-cap); }
  .sender strong { font: var(--type-body); font-weight: 700; overflow-wrap: anywhere; }
  .actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s-2); }
  button {
    display: grid; place-items: center; text-align: center; min-height: var(--tap); border: 0;
    border-radius: var(--r-m); padding: var(--s-2); font: var(--type-body); font-weight: 600;
  }
  .accept { color: var(--success-text); background: var(--success-soft); }
  .decline { color: var(--danger-text); background: var(--danger-soft); }
  button:active:not(:disabled) { transform: scale(.97); }
  button:disabled { opacity: .6; }
  @keyframes invitation-in { from { transform: translateY(-100%); } to { transform: translateY(0); } }
  :global(html.lowfx) .invite { animation: none; }
  @media (prefers-reduced-motion: reduce) { .invite { animation: none; } }
</style>
