<script lang="ts">
  // /kit: every ds/ component in every state, for designers and the screenshot tests (e2e/kit.spec.ts). Not linked from
  // the app; English only (it is not a student's screen). Theme: ?theme=light, or the switch at the top.
  import Avatar from '../Avatar.svelte';
  import Badge from '../Badge.svelte';
  import Button from '../Button.svelte';
  import Chip from '../Chip.svelte';
  import ChipRow from '../ChipRow.svelte';
  import EmptyState from '../EmptyState.svelte';
  import GlassPill from '../GlassPill.svelte';
  import IconButton from '../IconButton.svelte';
  import ListGroup from '../ListGroup.svelte';
  import ListRow from '../ListRow.svelte';
  import MediaCard from '../MediaCard.svelte';
  import PostCard from '../PostCard.svelte';
  import SearchBar from '../SearchBar.svelte';
  import SegmentedControl from '../SegmentedControl.svelte';
  import Sheet from '../Sheet.svelte';
  import Skeleton from '../Skeleton.svelte';
  import TabIsland from '../TabIsland.svelte';
  import TextField from '../TextField.svelte';
  import Toast from '../Toast.svelte';
  import TopBar from '../TopBar.svelte';
  import Cover from '../Cover.svelte';
  import { activeMenu, menu, type MenuItem } from '../../ui/menu';
  import { close, overlays } from '../../lib/state/ui.svelte';

  const IMG = '/icon-512.png';
  let theme = $state(new URLSearchParams(location.search).get('theme') === 'light' ? 'light' : 'dark');
  $effect(() => { document.documentElement.dataset.theme = theme; });

  let days = $state('today');
  let filters = $state({ music: true, sport: false, it: true });
  let seg2 = $state('events'), seg3 = $state('posts'), seg4 = $state('a');
  let tab = $state('today'), tab2 = $state('feed');
  let q = $state(''), q2 = $state('Library'), q3 = $state(''), q4 = $state('Hall 2');
  let on = $state(true), off = $state(false);
  let liked = $state(true), notLiked = $state(false);
  let peek = $state(true), medium = $state(true), large = $state(true);
  let f1 = $state(''), f2 = $state('Aigerim'), f3 = $state('not-an-email'), f4 = $state(''), f5 = $state('Looking for a team for the hackathon.');
  const tabs = [
    { id: 'today', label: 'Today', icon: 'ticket' as const },
    { id: 'map', label: 'Map', icon: 'map' as const },
    { id: 'clubs', label: 'Clubs', icon: 'users' as const },
    { id: 'feed', label: 'Feed', icon: 'forum' as const, badge: true },
  ];
  const nop = () => {};
  const layers: MenuItem[] = [
    { label: 'New', checked: true, onselect: nop },
    { label: 'Classic', checked: false, onselect: nop },
    { label: 'Auto', checked: false, line: true, onselect: nop },
    { label: 'Dark', checked: true, onselect: nop },
    { label: 'Share', line: true, onselect: nop },
    { label: 'Report a problem', destructive: true, onselect: nop },
  ];
  const edit: MenuItem[] = [{ label: 'Edit', onselect: nop }, { label: 'Share', onselect: nop }];
  function escape(e: KeyboardEvent) {
    const shown = activeMenu();
    if (e.key === 'Escape' && shown) close(shown.id, true);
  }
  const long = 'Who is going to the Spring Hackathon? We need one more frontend person and a designer.\nWe meet in Hall 2 at 18:30, bring a laptop.\nPizza is on the organisers.\nThe theme is announced at the start.\nTeams of up to four.\nPrizes for the top three teams, and every finished project gets a certificate.';
</script>

<svelte:window onkeydown={escape} />

<div class="ds kit">
  <TopBar title="Kit" caption="Design system v1.0">
    {#snippet trailing()}
      <SegmentedControl label="Theme" bind:value={theme} options={[{ value: 'dark', label: 'Dark' }, { value: 'light', label: 'Light' }]} />
    {/snippet}
  </TopBar>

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
        <TopBar variant="floating">
          {#snippet leading()}<IconButton icon="arrow-left" label="Back" variant="glass" />{/snippet}
          {#snippet trailing()}<IconButton icon="share" label="Share" variant="glass" /><IconButton icon="more" label="More" variant="glass" />{/snippet}
        </TopBar>
      </div>
    </section>

    <section>
      <h2>3 Chip</h2>
      <ChipRow label="Days" mode="choice">
        {#each [['today', 'Today'], ['tomorrow', 'Tomorrow'], ['fri', 'Fri 12'], ['sat', 'Sat 13'], ['sun', 'Sun 14']] as [v, l] (v)}
          <Chip mode="choice" label={l} selected={days === v} onclick={() => (days = v)} />
        {/each}
      </ChipRow>
      <ChipRow label="Topics">
        <Chip label="Music" icon="bell" selected={filters.music} onclick={() => (filters.music = !filters.music)} />
        <Chip label="Sport" selected={filters.sport} onclick={() => (filters.sport = !filters.sport)} />
        <Chip label="IT" count={12} selected={filters.it} onclick={() => (filters.it = !filters.it)} />
        <Chip label="Disabled" disabled />
      </ChipRow>
    </section>

    <section>
      <h2>4 SegmentedControl</h2>
      <SegmentedControl label="Two" bind:value={seg2} options={[{ value: 'events', label: 'Events' }, { value: 'posts', label: 'Posts' }]} />
      <SegmentedControl label="Three" bind:value={seg3} options={[{ value: 'events', label: 'Events' }, { value: 'posts', label: 'Posts' }, { value: 'about', label: 'About' }]} />
      <SegmentedControl label="Four" bind:value={seg4} options={['a', 'b', 'c', 'd'].map((v) => ({ value: v, label: v.toUpperCase() }))} />
    </section>

    <section>
      <h2>5 TabIsland</h2>
      <div class="frame isle"><Cover src={IMG} alt="" ratio="wide" round="lg" /><TabIsland label="Tabs" items={tabs} bind:value={tab} /></div>
      <div class="frame isle"><TabIsland label="Tabs" items={tabs} bind:value={tab2} /></div>
    </section>

    <section>
      <h2>6 TopBar</h2>
      <div class="frame bar">
        <TopBar title="Today" caption="Tue, 14 October">
          {#snippet trailing()}<IconButton icon="search" label="Search" /><Avatar name="Dana Qa" size="s" />{/snippet}
        </TopBar>
      </div>
      <div class="frame bar">
        <Cover src={IMG} alt="" ratio="wide" round="lg" />
        <TopBar variant="compact" title="Today">
          {#snippet trailing()}<IconButton icon="search" label="Search" /><Avatar name="Dana Qa" size="s" />{/snippet}
        </TopBar>
      </div>
      <div class="frame short">
        <Cover src={IMG} alt="" ratio="wide" round="lg" />
        <TopBar variant="floating">
          {#snippet leading()}<IconButton icon="arrow-left" label="Back" variant="glass" />{/snippet}
          {#snippet trailing()}<GlassPill label="Floor 3" chevron /><GlassPill label="Layers" icon="layers" />{/snippet}
        </TopBar>
      </div>
    </section>

    <section>
      <h2>7 SearchBar</h2>
      <SearchBar placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q} />
      <SearchBar placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q2} />
      <div class="frame isle"><Cover src={IMG} alt="" ratio="wide" round="lg" /><SearchBar variant="island" placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q3} /></div>
      <div class="frame isle"><SearchBar variant="island" placeholder="Search or ask" label="Search" clearLabel="Clear" bind:value={q4} /></div>
    </section>

    <section>
      <h2>8 MediaCard</h2>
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
      <h2>9 ListRow</h2>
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
      <h2>10 PostCard</h2>
      <div class="flat">
        <PostCard author={{ name: 'Ali Qa' }} time="2 h" topic="Hackathon" text={long} replies={4} likes={11} bind:liked more="more"
          labels={{ reply: 'Reply', like: 'Like', share: 'Share', menu: 'More' }} />
        <PostCard author={{ name: 'Bota Qa', src: IMG }} time="5 min" text="A short post with a picture." media={{ src: IMG, alt: 'A picture' }} bind:liked={notLiked}
          more="more" labels={{ reply: 'Reply', like: 'Like', share: 'Share', menu: 'More' }} />
      </div>
    </section>

    <section>
      <h2>11 Sheet</h2>
      <p class="note">peek · medium with a CTA footer · large with a header</p>
      <div class="frame sheet">
        <Sheet bind:open={peek} detent="peek" label="Place">
          <ListRow title="Library" subtitle="Floor 3 · open till 22:00" />
        </Sheet>
      </div>
      <div class="frame sheet">
        <Cover src={IMG} alt="" ratio="hero" round="lg" />
        <Sheet bind:open={medium} detent="medium" title="Spring Hackathon">
          <p class="text">Description in body type. The CTA footer stays at the sheet's visible bottom.</p>
          {#snippet footer()}<Button variant="primary" size="l" full>Going</Button>{/snippet}
        </Sheet>
      </div>
      <div class="frame sheet">
        <Sheet bind:open={large} detent="large" title="Profile" close="Close">
          <ListGroup><ListRow icon="calendar" title="My events" chevron onclick={nop} /><ListRow icon="bookmark" title="Saved" chevron onclick={nop} /></ListGroup>
        </Sheet>
      </div>
    </section>

    <section>
      <h2>12 Menu</h2>
      <div class="frame menu">
        <div class="end">
          <GlassPill label="Layers" icon="layers" haspopup="menu" onclick={(e) => menu(e.currentTarget as Element, layers, 'end')} />
        </div>
      </div>
      <div><GlassPill label="Closed menu" chevron haspopup="menu" onclick={(e) => menu(e.currentTarget as Element, edit, 'start')} /></div><!-- its own width, not the column's -->
    </section>

    <section>
      <h2>13 Avatar</h2>
      <div class="wrap mid">
        <Avatar name="Dana Qa" size="xs" /><Avatar name="Dana Qa" size="s" /><Avatar name="Dana Qa" size="m" /><Avatar name="Dana Qa" size="l" />
        <Avatar name="Logo" src={IMG} size="l" /><Avatar name="Ali Qa" size="m" status /><Avatar name="Bota" src={IMG} size="l" status />
      </div>
    </section>

    <section>
      <h2>14 TextField</h2>
      <TextField label="Name" placeholder="Your name" bind:value={f1} helper="As on your student card" />
      <TextField label="Name" bind:value={f2} />
      <TextField label="Email" bind:value={f3} error="This doesn't look like an email" />
      <TextField label="Disabled" bind:value={f4} placeholder="Can't type here" disabled />
      <TextField label="Post" multiline maxlength={500} placeholder="Write…" bind:value={f5} />
    </section>

    <section>
      <h2>15 Badge</h2>
      <div class="wrap mid">
        <Badge label="Hackathon" /><Badge variant="live" label="Now" /><Badge variant="count" label={3} /><Badge variant="count" label={128} />
      </div>
      <div class="frame badge"><Cover src={IMG} alt="" ratio="header" round="lg" /><span class="on"><Badge variant="on-media" label="Free" /></span></div>
    </section>

    <section>
      <h2>16 Feedback</h2>
      <div class="frame toast"><Toast text="Saved" /></div>
      <div class="frame toast"><Toast text="Post deleted" action="Undo" /></div>
      <ListGroup>
        <div class="skrow"><Skeleton shape="thumb" /><span class="sklines"><Skeleton width="70%" /><Skeleton width="40%" /></span></div>
        <div class="skrow"><Skeleton shape="avatar" /><span class="sklines"><Skeleton width="55%" /><Skeleton width="30%" /></span></div>
      </ListGroup>
      <Skeleton shape="cover" label="Loading" />
      <EmptyState icon="calendar" title="Nothing today" text="No events left for today. The week has more." action="See the week" />
    </section>
  </main>
</div>

{#each overlays as o (o.id)}<o.component {...o.props} overlay={o} />{/each}

<style>
  .kit {
    height: var(--app-height); overflow-y: auto; overscroll-behavior: contain; background: var(--color-bg); color: var(--color-text-1); font: var(--type-body);
    padding-top: var(--safe-top);
  }
  main { display: flex; flex-direction: column; gap: var(--space-8); max-width: var(--content-max); margin: 0 auto; padding: var(--space-3) var(--gutter) var(--space-16); }
  section { display: flex; flex-direction: column; gap: var(--space-3); }
  h2 { margin: 0; font: var(--type-title-2); letter-spacing: var(--tracking-title); }
  .note { margin: 0; font: var(--type-caption); color: var(--color-text-2); }
  .text { margin: 0; font: var(--type-body); color: var(--color-text-1); }
  .wrap { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; }
  .mid { gap: var(--space-3); }
  .rail { display: flex; gap: var(--space-3); overflow-x: auto; scrollbar-width: none; margin: 0 calc(var(--gutter) * -1); padding: 0 var(--gutter); }
  .flat { margin: 0 calc(var(--gutter) * -1); }
  /* a frame holds a fixed layer in place: a transform makes it the fixed elements' containing block */
  .frame { position: relative; transform: translateZ(0); overflow: hidden; border-radius: var(--radius-lg); background: var(--color-surface-1); }
  .frame > :global(.cover) { position: absolute; inset: 0; height: 100%; aspect-ratio: auto; }
  .short { height: calc(var(--space-16) * 2.5); }
  .isle { height: calc(var(--island-h) + var(--space-8)); }
  .bar { min-height: calc(var(--topbar-h) + var(--space-8)); }
  .sheet { height: calc(var(--space-16) * 6); }
  .menu { height: calc(var(--space-16) * 7); padding: var(--space-4); }
  .end { display: flex; justify-content: flex-end; }
  .badge { height: calc(var(--space-16) * 1.5); }
  .on { position: absolute; top: var(--space-4); left: var(--space-4); }
  .toast { height: calc(var(--space-16) + var(--space-8)); --island-clearance: var(--space-6); }
  .skrow { display: flex; align-items: center; gap: var(--space-3); padding: var(--space-3) var(--space-4); }
  .sklines { flex: 1; display: flex; flex-direction: column; }
</style>
