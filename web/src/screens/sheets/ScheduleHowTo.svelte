<script lang="ts">
  // How the week gets into the app: the portal's schedule page saved on the phone and sent to
  // the bot, which reads the whole week (server portal.py) and answers "found N classes". iPhone: Safari's Share ->
  // Options -> Web Archive -> Telegram; Android: Chrome's "Download page" (.mht). Offered from Today's card until a
  // schedule is there (not right after the sign-in: one thing at a time).
  // The portal is the big button (the pinned one; no "open the bot", the steps say it), and
  // the iPhone way is shown as his own screen recording (public/howto: his face, his classes' teachers and his contacts blurred, the upload sped up, 14 s, no sound).
  // Only this phone's own steps (a computer still sees both), and the recording is an animated WebP:
  // an <img> loops by itself where Telegram's iOS webview never played the mp4, muted and play() or not.
  // While the timetable can come from pictures (session.me.timetablePhoto), they are the big button and the file folds under it.
  // `addLang` (the Week sheet's "Add a language"): the lead says to switch the portal's language first; the same page
  // sent again adds that language's names.
  import CalendarDays from '@lucide/svelte/icons/calendar-days';
  import ExternalLink from '@lucide/svelte/icons/external-link';
  import { close, type Overlay } from '../../lib/state/ui.svelte';
  import { session } from '../../lib/state/session.svelte';
  import { sheets } from '../../lib/state/sheets';
  import { t, type Key } from '../../lib/i18n/index.svelte';
  import { haptic, onAndroid, onIos, openLink } from '../../lib/tg';
  import { UNINET } from '../../lib/uninet';
  import Sheet from '../../ui/Sheet.svelte';
  import Button from '../../ui/Button.svelte';
  import Group from '../../ui/Group.svelte';
  import Row from '../../ui/Row.svelte';
  import Notice from '../../ui/Notice.svelte';
  import PicturePick from './PicturePick.svelte';

  let { overlay, addLang = false }: { overlay: Overlay; addLang?: boolean } = $props();
  const photo = $derived(!addLang && session.me?.timetablePhoto !== undefined);
  let file = $state(false), said = $state<Key | null>(null); // why no picture was read
  function read(r: { ok: number; n: number; why: Key | null }) {
    said = r.ok ? null : r.why;
    if (!r.ok) { haptic.error(); return; }
    haptic.ok();
    close(overlay.id, false);
    void sheets.schedCheck(r);
  }
  const toPortal = () => { haptic.tap(); openLink(UNINET.schedule, false, onIos); }; // only Safari saves the page as a Web Archive
  const steps = (os: 'iphone' | 'android') => ([1, 2, 3] as const).map((i) => t(`sched.${os}${i}`));
  const oss = onIos ? (['iphone'] as const) : onAndroid ? (['android'] as const) : (['iphone', 'android'] as const);
</script>

{#snippet steps3()}
  <div class="oss">
    {#each oss as os (os)}
      {#if os === 'iphone'}
        <img class="phone" src="howto/schedule-iphone.webp" width="360" height="780" alt={t('sched.video')} />
      {/if}
      <Group caption={t(`sched.${os}`)}>
        {#each steps(os) as s, i (i)}<Row dense title={s}>{#snippet lead()}<b class="n num">{i + 1}</b>{/snippet}</Row>{/each}
      </Group>
    {/each}
  </div>
  <p class="t-foot note">{t('sched.privacy')}</p>
{/snippet}

<Sheet {overlay} title={t(addLang ? 'cap.addLanguage' : 'sched.howTitle')} icon={CalendarDays}>
  <p class="t-callout lead">{t(addLang ? 'sched.langLead' : 'sched.howLead')}</p>
  {#if photo}
    <p class="t-callout lead">{t('tt.note')}</p>
    {#if said}<div class="oss"><Notice tone="warning" text={t(said)} /></div>{/if}
    <div class="oss"><Group><Row title={t('tt.file')} accessory="disclosure" open={file} onclick={() => { haptic.tap(); file = !file; }} /></Group></div>
    {#if file}
      {@render steps3()}
      <div class="acts btns portal"><Button kind="secondary" size="l" full onclick={toPortal}>{#snippet icon()}<ExternalLink size={18} />{/snippet}{t('sched.portal')}</Button></div>
    {/if}
  {:else}{@render steps3()}{/if}
  {#snippet footer()}
    <div class="acts btns">
      {#if photo}<PicturePick label={t('tt.pick')} onread={read} />
      {:else}<Button kind="primary" size="l" full onclick={toPortal}>{#snippet icon()}<ExternalLink size={18} />{/snippet}{t('sched.portal')}</Button>{/if}
    </div>
  {/snippet}
</Sheet>

<style>
  .lead { color: var(--text-2); margin: var(--s-1) 0 0; text-align: center; }
  .oss { display: flex; flex-direction: column; gap: var(--gap-group); margin-top: var(--s-5); }
  /* the recording in a phone's outline: rounded like the screen it came from */
  .phone { display: block; width: min(42vw, 156px); height: auto; aspect-ratio: 360 / 780; margin: 0 auto;
    border-radius: var(--r-xl); background: var(--line-2); object-fit: cover;
    box-shadow: 0 0 0 4px var(--line-2), var(--shadow-thumb); }
  .n { flex: none; width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; background: var(--accent-soft); color: var(--accent-text); font: 700 var(--fs-sub)/1 var(--font-text); }
  .note { margin: 14px var(--s-1) 0; text-align: center; }
  .portal { margin-top: var(--s-4); }
  .acts { display: flex; }
</style>
