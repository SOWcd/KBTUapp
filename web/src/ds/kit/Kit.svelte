<script lang="ts">
  // /kit: every ds/ component in every state, for designers and the screenshot tests (e2e/kit.spec.ts). Not linked from
  // the app; English only (it is not a student's screen). Theme: ?theme=light. ds/ holds only what a screen uses: a part
  // with a twin in ui/ (bars, sheets, menus, toasts, empty and loading states) is ui/'s.
  import Avatar from '../Avatar.svelte';
  import Badge from '../Badge.svelte';
  import Button from '../Button.svelte';
  import IconButton from '../IconButton.svelte';
  import ListGroup from '../ListGroup.svelte';
  import ListRow from '../ListRow.svelte';
  import MediaCard from '../MediaCard.svelte';
  import SearchBar from '../SearchBar.svelte';
  import Cover from '../Cover.svelte';

  const IMG = '/icon-512.png';
  document.documentElement.dataset.theme = new URLSearchParams(location.search).get('theme') === 'light' ? 'light' : 'dark';

  let q = $state(''), q2 = $state('Library'), q3 = $state(''), q4 = $state('Hall 2');
  let on = $state(true), off = $state(false);
  const nop = () => {};
</script>

<div class="ds kit">
  <h1>Kit</h1>

  <main>
    <section>
      <h2>1 Button</h2>
      <div class="wrap">
        <Button variant="primary" size="l">Going</Button>
        <Button size="l">Secondary L</Button>
      </div>
      <div class="wrap">
        <Button variant="primary">Primary</Button><Button>Secondary</Button><Button variant="ghost">Ghost</Button><Button variant="destructive">Delete</Button>
      </div>
      <div class="wrap">
        <Button variant="primary" size="s">Publish</Button><Button size="s">Join</Button><Button size="s" variant="ghost">Cancel</Button><Button size="s" variant="destructive">Remove</Button>
      </div>
      <div class="wrap">
        <Button icon="calendar">With icon</Button><Button variant="primary" loading>Loading</Button><Button loading>Loading</Button>
        <Button variant="primary" disabled>Disabled</Button><Button disabled>Disabled</Button>
      </div>
      <Button variant="primary" size="l" full>Full width (sheet CTA)</Button>
    </section>

    <section>
      <h2>2 IconButton</h2>
      <div class="wrap">
        <IconButton icon="share" label="Share" /><IconButton icon="share" label="Share" variant="filled" />
        <IconButton icon="bookmark" label="Save" variant="filled" selected /><IconButton icon="share" label="Share" disabled />
        <IconButton icon="x" label="Close" size="s" /><IconButton icon="x" label="Close" size="s" variant="filled" />
        <IconButton icon="heart" label="Like" size="s" variant="filled" selected />
      </div>
      <div class="frame short">
        <Cover src={IMG} alt="" ratio="header" round="lg" />
        <div class="float"><IconButton icon="arrow-left" label="Back" variant="glass" /><IconButton icon="share" label="Share" variant="glass" /><IconButton icon="more" label="More" variant="glass" /></div>
      </div>
    </section>

    <section>
      <h2>3 SearchBar</h2>
      <SearchBar placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q} />
      <SearchBar placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q2} />
      <div class="frame isle"><Cover src={IMG} alt="" ratio="wide" round="lg" /><SearchBar variant="island" placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q3} /></div>
      <div class="frame isle"><SearchBar variant="island" placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q4} /></div>
    </section>

    <section>
      <h2>4 MediaCard</h2>
      <MediaCard variant="hero" src={IMG} alt="Hackathon poster" title="Spring Hackathon: 24 hours, teams of four" meta="18:30 · Hall 2">
        {#snippet badges()}<Badge variant="live" label="Now" /><Badge variant="on-media" label="Free" />{/snippet}
        {#snippet action()}<IconButton icon="bookmark" label="Save" size="s" />{/snippet}
      </MediaCard>
      <MediaCard variant="wide" src={IMG} alt="Concert poster" title="Open Mic night with a title long enough to wrap onto a second line and clamp" meta="Fri 12 · 19:00 · Assembly hall, main building" />
      <MediaCard variant="wide" alt="" monogram="OM" title="No picture: the club's monogram" meta="Sat 13 · 12:00" />
      <div class="rail">
        <MediaCard variant="compact" src={IMG} alt="" title="Chess" meta="Records" />
        <MediaCard variant="compact" alt="" monogram="GO" title="Go" meta="New" />
        <MediaCard variant="compact" alt="" monogram="QZ" title="Quiz night" />
      </div>
    </section>

    <section>
      <h2>5 ListRow</h2>
      <ListRow inline title="Classes" bind:toggle={on} />
      <ListRow inline title="Classes off" bind:toggle={off} />
      <ListRow inline title="Classes unavailable" toggle={false} disabled />
      <ListGroup>
        <ListRow icon="calendar" title="My events" chevron onclick={nop} />
        <ListRow icon="users" title="My clubs" value="4" chevron onclick={nop} />
        <ListRow icon="moon" title="Theme" value="Dark" chevron onclick={nop} />
        <ListRow icon="bell" title="Notifications" bind:toggle={on} />
        <ListRow icon="settings" title="Switch off" bind:toggle={off} />
        <ListRow icon="settings" title="Disabled row" disabled onclick={nop} />
        <ListRow title="Log out" danger onclick={nop} />
      </ListGroup>
      <ListGroup>
        <ListRow avatar={{ name: 'Open Mic' }} title="Open Mic" subtitle="Music · 240 members">
          {#snippet trailing()}<Button size="s">Join</Button>{/snippet}
        </ListRow>
        <ListRow thumb={{ src: IMG, alt: '' }} title="Spring Hackathon" subtitle="18:30 · Hall 2" chevron href="#kit" />
        <ListRow thumb={{ alt: '' }} title="A very long title that runs past the edge of the row and ends with an ellipsis" subtitle="A subtitle long enough to need two lines on a narrow phone, then it clamps at two" />
        <ListRow icon="forum" title="Replies">{#snippet trailing()}<Badge variant="count" label={3} />{/snippet}</ListRow>
      </ListGroup>
    </section>

    <section>
      <h2>6 Avatar</h2>
      <div class="wrap mid">
        <Avatar name="Dana Qa" size="xs" /><Avatar name="Dana Qa" size="s" /><Avatar name="Dana Qa" size="m" /><Avatar name="Dana Qa" size="l" />
        <Avatar name="Logo" src={IMG} size="l" /><Avatar name="Ali Qa" size="m" status /><Avatar name="Bota" src={IMG} size="l" status />
      </div>
    </section>

    <section>
      <h2>7 Badge</h2>
      <div class="wrap mid">
        <Badge label="Hackathon" /><Badge variant="live" label="Now" /><Badge variant="count" label={3} /><Badge variant="count" label={128} />
      </div>
      <div class="frame badge"><Cover src={IMG} alt="" ratio="header" round="lg" /><span class="on"><Badge variant="on-media" label="Free" /></span></div>
    </section>
  </main>
</div>

<style>
  .kit {
    height: var(--app-height); overflow-y: auto; overscroll-behavior: contain; background: var(--color-bg); color: var(--color-text-1); font: var(--type-body);
    padding-top: var(--safe-top);
  }
  main { display: flex; flex-direction: column; gap: var(--space-8); max-width: var(--content-max); margin: 0 auto; padding: var(--space-3) var(--gutter) var(--space-16); }
  section { display: flex; flex-direction: column; gap: var(--space-3); }
  h1 { margin: 0; padding: var(--space-3) var(--gutter) 0; font: var(--type-display); letter-spacing: var(--tracking-display); }
  h2 { margin: 0; font: var(--type-title-2); letter-spacing: var(--tracking-title); }
  .wrap { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
  .mid { gap: var(--space-3); }
  .rail { display: flex; gap: var(--space-3); overflow-x: auto; scrollbar-width: none; margin: 0 calc(var(--gutter) * -1); padding: 0 var(--gutter); }
  /* a frame holds a fixed layer in place: a transform makes it the fixed elements' containing block */
  .frame { position: relative; transform: translateZ(0); overflow: hidden; border-radius: var(--radius-lg); background: var(--color-surface-1); }
  .frame > :global(.cover) { position: absolute; inset: 0; height: 100%; aspect-ratio: auto; }
  .float { position: absolute; inset: var(--space-4) var(--space-4) auto; display: flex; gap: var(--space-2); }
  .float > :global(:first-child) { margin-right: auto; }
  .short { height: calc(var(--space-16) * 2.5); }
  .isle { height: calc(var(--island-h) + var(--space-8)); }
  .badge { height: calc(var(--space-16) * 1.5); }
  .on { position: absolute; top: var(--space-4); left: var(--space-4); }
  .rail::-webkit-scrollbar { display: none; }
</style>
