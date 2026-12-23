<script lang="ts">
  // The one write-and-send bar (comments, the assistant, forum replies): a field that grows to five lines and a send
  // button; Enter sends, Shift+Enter breaks the line. "Send as" (the forum) is a Menu on my avatar at the start, and the
  // placeholder says which one is on (the caller's words), never a silent toggle.
  //   value (bindable), placeholder, onsend, sending (the button spins), maxlength, label (the send button's name)
  //   as  { me, anon, onchange }: me as the first choice, anonymous (the mask) as the second
  //   pill  one rounded field with the send button inside its right end (the AI apps' bar: the assistant; with `as`,
  //     my face inside its left end: the forum's comments)
  //   glass  the pill as the screen's floating glass bar (the assistant, a whole-screen page: never inside a sheet's
  //     own surface); lead: a control before the field, tools: more before the send button (a mic)
  //   focus  takes the focus as it mounts (a stand-in field may hold it till then: App's assistant); its words count as unsent;
  //     a microtask later, so Sheet's unsent-text guard (its onMount runs after ours) sees the focus
  import type { Snippet } from 'svelte';
  import { glass as lit } from './glass';
  import ArrowUp from '@lucide/svelte/icons/arrow-up';
  import VenetianMask from '@lucide/svelte/icons/venetian-mask';
  import Avatar from './Avatar.svelte';
  import IconButton from './IconButton.svelte';
  import { menu } from './menu';
  import { grow } from './grow';
  import { t } from '../lib/i18n/index.svelte';

  type Me = { id: number; name: string; avatar?: string | null };
  type Props = { value?: string; placeholder: string; onsend: () => void; sending?: boolean; maxlength?: number; label?: string;
    as?: { me: Me; anon: boolean; onchange: (anon: boolean) => void }; pill?: boolean; glass?: boolean; lead?: Snippet; tools?: Snippet; focus?: boolean; hasAttachment?: boolean; blocked?: boolean; onpaste?: (event: ClipboardEvent) => void };
  let { value = $bindable(''), placeholder, onsend, sending = false, maxlength = 500, label, as, pill = false, glass = false, lead, tools, focus = false, hasAttachment = false, blocked = false, onpaste }: Props = $props();

  const empty = $derived(!value.trim() && !hasAttachment);
  const send = () => { if (!empty && !sending && !blocked) onsend(); };
  const key = (e: KeyboardEvent) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } };
  /** A tap on the bar's own buttons leaves the focus in the field: the keyboard stays up, so the next message is typed
   *  right after the last one was sent. */
  function keepKeyboard(bar: HTMLElement) {
    const hold = (e: MouseEvent) => {
      if ((e.target as Element).closest('button') && document.activeElement?.tagName === 'TEXTAREA' && bar.contains(document.activeElement)) e.preventDefault();
    };
    bar.addEventListener('mousedown', hold);
    return () => bar.removeEventListener('mousedown', hold);
  }
  function who(e: MouseEvent) {
    if (!as) return;
    const a = as;
    menu(e.currentTarget as Element, [
      { label: a.me.name, checked: !a.anon, onselect: () => a.onchange(false) },
      { label: t('bd.asAnon'), icon: VenetianMask, checked: a.anon, onselect: () => a.onchange(true) },
    ], 'start');
  }
</script>

<div class={['cmp', { pill: pill || glass, 'glass glass-pill bar': glass, led: !!lead }]} {@attach glass && ((el) => lit(el as HTMLElement).destroy)} {@attach keepKeyboard}>
  {@render lead?.()}
  {#if as}
    <button class="as" aria-haspopup="menu" aria-label={as.anon ? t('bd.asAnon') : as.me.name} onclick={who}>
      {#if as.anon}<span class="mask"><VenetianMask size={18} strokeWidth={2} /></span>
      {:else}<Avatar person={as.me} size={32} tappable={false} />{/if}
    </button>
  {/if}
  <textarea bind:value rows="1" {maxlength} {placeholder} enterkeyhint="send" data-unsent={focus || undefined}
    {@attach (el) => { if (focus) queueMicrotask(() => { if (el.isConnected) el.focus({ preventScroll: true }); }); }} onkeydown={key} {onpaste} use:grow={132}></textarea>
  {@render tools?.()}
  <IconButton kind="filled" icon={ArrowUp} size={pill || glass ? 's' : 'm'} label={label ?? t('cm.send')} disabled={empty || blocked} loading={sending} onclick={send} />
</div>

<style>
  .cmp { display: flex; align-items: flex-end; gap: var(--s-2); }
  .as { flex: none; width: var(--ctl-m); height: var(--ctl-m); display: grid; place-items: center; border-radius: var(--r-full); }
  .mask { width: 32px; height: 32px; display: grid; place-items: center; border-radius: var(--r-full); background: var(--surface-3); color: var(--text); }
  textarea { flex: 1; min-width: 0; min-height: var(--ctl-m); padding: 11px var(--s-4); border-radius: var(--r-l); resize: none;
    background: var(--fill); color: var(--text); font: 450 var(--fs-row)/1.3 var(--font-text); letter-spacing: -0.012em; }
  /* the placeholder stays one line (a wrapped one grew the empty field to two) */
  textarea::placeholder { color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  /* the pill: the field's ground on the whole bar, the button 4 px in from its right end; a pill on one line (28 px past its half height), a rounded block as it grows */
  .pill { gap: 0; padding: 4px; border-radius: var(--r-xl); background: var(--fill); }
  .pill textarea { min-height: var(--ctl-s); padding: 7px var(--s-2) 7px var(--s-4); background: none; border-radius: 0; }
  /* "send as" inside the pill: the send button's size at the other end, its hit area still 44 */
  .pill .as { position: relative; width: var(--ctl-s); height: var(--ctl-s); }
  .pill .as::after { content: ''; position: absolute; inset: -4px; }
  .pill .as + textarea { padding-left: var(--s-2); }
  .pill .mask { background: var(--text); color: var(--sheet); } /* anonymous is on: the mask in ink, plain to see on the field's ground */
  /* the glass bar: taller, its round controls 6 px in; a lead control takes the field's own inset */
  .bar { padding: 6px; border-radius: var(--r-l); background-color: var(--glass-regular); --plain-ink: var(--text-2); }
  .led textarea { padding-left: var(--s-1); }
</style>
