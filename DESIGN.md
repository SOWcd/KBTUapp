# KBTU App — Design System v1.0 (DESIGN.md)
UI words below are English glosses; the app's real strings (ru/kk/en) live in `web/src/lib/i18n/`.
Svelte web app · Telegram Mini App + iOS/Android home-screen PWA. Values live in `web/src/ds/tokens.css`; this file says how to use them. Components live in `web/src/ds/`, every one in every state on the internal `/kit` page.

## 1. Principles
1. **Black & white.** UI chrome is monochrome. Colour comes only from content (photos, covers). Accent = white on dark, black on light. No blue anywhere (links, focus, selection, toggles).
2. **Content is flat, chrome floats.** Glass exists on exactly 3 floating layers (§6). Everything else is solid.
3. **One primary action per view** — the only accent-filled button on screen.
4. **Premium = restraint.** Big type, generous space, hairlines. No coloured icon tiles, no emoji as icons, no decorative gradients, no mascots, no ALL CAPS.
5. **Life comes from motion, not colour.** One 3D particle field per screen at most; shimmer only clipped inside an object.
6. **HIG frame.** Large titles, 44pt targets, sheets with detents, system fonts, safe areas.
7. **Closed system.** If it is not one of the 16 components, extend the system first, then ship.

## 2. Type
System stack (`--font-sans`: SF on Apple, Roboto on Android), no webfonts. Use only `font: var(--type-*)`.

| Token | Size/Line | Weight | Tracking | Use |
|---|---|---|---|---|
| display | 34/40 | 700 | -0.02em | Root large titles |
| title-1 | 28/34 | 700 | -0.02em | Event/club name on detail |
| title-2 | 22/28 | 600 | -0.01em | Card titles, section heads |
| headline | 17/22 | 600 | 0 | Row emphasis, sheet titles, L buttons |
| body / body-strong | 17/24 | 400 / 600 | 0 | Reading text, inputs |
| callout / callout-strong | 15/20 | 400 / 600 | 0 | Meta, chips, M buttons |
| caption / caption-strong | 13/18 | 400 / 600 | 0 | Timestamps, helpers, S buttons |
| micro | 11/14 | 600 | 0.01em | Tab labels, badges |

Rules: sizes are in rem and layouts must survive 130% text. Max 3 type styles per region. Titles clamp at 2 lines, meta at 1. Times, counts and scores use `font-variant-numeric: tabular-nums`. Headings use `text-wrap: balance`.

## 3. Colour (dark default · light via `[data-theme=light]`)
| Token | Dark | Light | Use |
|---|---|---|---|
| bg | #000000 | #FFFFFF | App background |
| surface-1 / 2 / 3 | #111111 / #1C1C1C / #262626 | #F5F5F5 / #EDEDED / #E6E6E6 | Grouped lists / raised / avatars, thumbs |
| fill-1 / 2 / 3 | white 6 / 10 / 16% | black 4 / 7 / 12% | Neutral control fills, pressed states |
| text-1 / 2 / 3 | #FFFFFF / #ABABAB / #8C8C8C | #000000 / #4D4D4D / #636363 | Primary / secondary / tertiary (all ≥4.5:1 up to surface-3) |
| text-disabled | #5C5C5C | #A3A3A3 | Disabled only |
| accent / on-accent | #FFFFFF / #000000 | #000000 / #FFFFFF | Primary button, selected chip, toast |
| separator | white 10% | black 10% | Hairlines |
| border-control | white 36% | black 45% | Input borders (≥3:1) |
| danger / success / warning | #FF453A / #30D158 / #FFD60A | #D70015 / #1A7F37 / #9A6700 | Text or 6px dot only, never a fill |
| on-media / on-media-2 | #FFFFFF / white 78% | same | Text over covers, both themes |

Links are text-1 with an underline. Default theme is Dark; Light and System are opt-in in Profile. In Telegram, read only `colorScheme`, ignore the `themeParams` palette, and call `setHeaderColor` / `setBackgroundColor` with `bg`.

## 4. Spacing
4pt grid: `--space-0-5…16` = 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64.
- Screen gutter is 16.
- Gaps: card to card 12, section to section 32, section header to content 12, icon to label 8.
- Content max width is 560, centred. Horizontal rails bleed to the screen edge and start at the gutter.

## 5. Radii
`xs 8` thumbs · `sm 12` inputs, media inside posts · `md 16` grouped lists, menus · `lg 24` covers, sheet top · `full` buttons, chips, pills, islands, avatars.
Nested radius = outer radius − padding (min 8).

## 6. Elevation & glass
- **Level 0:** `bg`.
- **Level 1:** solid `surface-*` with an inset hairline and no shadow.
- **Level 2:** glass, used only on these 3 layers:
  - **G1 Bottom island** — TabIsland, island SearchBar, thread reply bar. Thin glass.
  - **G2 Top controls** — compact TopBar, floating pills and IconButtons over map or media. Thin glass.
  - **G3 Sheet & Menu** — thick glass.
- **Recipe (thin, G1/G2):** `background: var(--glass-thin-bg)` (translucent); `backdrop-filter: var(--glass-filter)` (blur + saturate + brightness dim — the dim keeps text readable over a bright photo); `box-shadow: var(--glass-highlight), var(--glass-inner), var(--shadow-float)`. The highlight is a bright inset line at the top edge. The inner depth (`--glass-inner`) adds a soft white at the lit edge and a soft dark opposite, reading as physical glass thickness. The rim is a `::after` gradient ring (`--glass-rim`, radial, brighter at the top where the light hits), drawn with the mask-composite hollow technique; it replaces a plain border.
- **Recipe (thick, G3):** `background: var(--glass-thick-bg)` (near-opaque); same filter and shadow minus inner depth; `box-shadow: var(--glass-highlight), var(--shadow-float)`. Rim is a uniform faint edge (`--glass-border`).
- **One Glass primitive:** both recipes are a single `Glass` component (`thick` prop). Every glass surface in the app uses this one component; no inline `backdrop-filter` anywhere else (lint rule 15).
- **Never:** glass on cards, rows, in-flow buttons or chips, badges, toasts. The one exception is the Today card's plate (§10 HeroCard): drawn glass over a picture frosted once, never a backdrop filter in a list that scrolls. No glass on glass; controls inside a sheet use `fill-*`. `--shadow-float` is the only shadow, apart from the segment thumb.
- **Fallbacks:** without `backdrop-filter`, with `prefers-reduced-transparency`, or with power saving (`html.lowfx`), the solid `--glass-*-solid` tokens apply automatically and inner depth is removed.

## 7. Motion
- **Durations:** `instant 120` press · `fast 200` state, menu · `base 320` navigation, island · `slow 480` sheet fallback.
- **Easing:** `--ease-standard` by default, `--ease-out` for entrances, `--ease-in` for exits.
- **Sheet:** Svelte `spring({ stiffness: 0.14, damping: 0.82 })`, interruptible, follows the finger.
- **Press:** scale `.97` and opacity `.85`. Animate only `transform` and `opacity`.
- **Shimmer:** `--shimmer-gradient` sweeping 1.6s linear, clipped by the object's own radius. Allowed in Skeleton, loading covers and assistant answer placeholders. Never on page backgrounds, never full-screen.
- **Particles** (`ParticleField` primitive):
  - Monochrome points in `--particle-color` on `bg`, slow drift with gyro or pointer parallax.
  - Max one per screen; allowed on the Today header, the search/assistant empty state and the Games hub hero.
  - Budget: ≤1200 points, DPR ≤2, 30fps on low-power devices.
  - Pause when off-screen or on `visibilitychange`; static poster under reduced motion.
- **Haptics (TMA):** `selectionChanged` on tab, chip or segment; `impact light` on a sheet detent; `notification` on success or error.

## 8. Iconography
- Phosphor Icons through the `Icon` primitive only. Regular weight everywhere; Fill weight only for the selected tab and toggled-on actions (liked, saved).
- Sizes 16 / 20 / 24 / 32, colour `currentColor`.
- Icons never sit in coloured tiles. If a container is needed, use a `fill-2` circle.
- No emoji in chrome. A standalone icon requires an `aria-label`.

## 9. Imagery & cover scrim
- **Ratios** (`Cover` primitive): hero 4:5, wide 3:2, compact 1:1, event sheet and club header 16:9. `object-fit: cover`, radius `lg`, inset hairline `separator`.
- **Bottom scrim** (`--scrim-cover`): black 92% at 0 → 60% at 50% → 0 at 80%. Overlay text must stay within the bottom 50% of the cover; otherwise put the text below the image.
- **Top scrim** (`--scrim-cover-top`): black 48% → 0 at 30%. Use only when controls sit on the image.
- Text on media is always `on-media`, in both themes. No tints, duotones or coloured overlays.
- **No image:** `surface-2` plus the club monogram (title-1, text-3). Never a coloured gradient.
- **Loading:** Skeleton shimmer inside the frame, then a 200ms fade-in.

## 10. Components (16)
Shared states: pressed (§7), disabled = opacity .4 and no pointer events, focus-visible = `--focus-ring`. Every interactive element has a ≥44×44 hit area; smaller visuals expand it with a pseudo-element.

1. **Button**
   - Variants: `primary` (accent / on-accent), `secondary` (fill-2 / text-1), `ghost` (transparent / text-1), `destructive` (fill-2 / danger).
   - Sizes: L 52h, pad-x 24, headline · M 44h, pad-x 20, callout-strong · S 32h, pad-x 12, caption-strong.
   - Radius full. Optional leading icon 20 with gap 8.
   - Loading: 20px spinner replaces the label and the width is locked.
   - Full-width only in sheet CTA bars and the club header.
2. **IconButton**
   - 44 circle with icon 24; S is a 32 visual with icon 20.
   - Variants: `plain`, `filled` (fill-2), `glass` (G1/G2 only).
   - Selected = accent background with on-accent icon.
3. **Chip**
   - 36h, pad-x 14, radius full, callout. Optional icon 16 or count.
   - Default fill-1 / text-2; selected accent / on-accent.
   - Lives in a horizontal scroll row (gap 8, bleeds to the edge, scroll-snap). Modes: `filter` (multi) and `choice` (single).
4. **SegmentedControl**
   - 36h, radius full, fill-1 track, padding 2, 2–4 equal segments, caption-strong.
   - Thumb is `--color-segment-thumb` and slides in 200ms. Selected text-1, others text-2.
5. **TabIsland** (G1)
   - Geometry: h 64, radius full, width `min(100% − 32px, 400px)`, centred, bottom `--island-bottom`.
   - 4 items: icon 24 + micro label, gap 2. Selected: Fill icon, text-1, `fill-2` pill (h 52, inset 6). Unselected: text-2.
   - Tapping the active tab scrolls to top, then pops to root. Badge dot is 8px.
   - Hides (translateY, 320ms) when the keyboard is open or a sheet is at `large`. Never hides on scroll.
   - Not rendered on Map, in-game or Search.
6. **TopBar**
   - `large` (in-flow, root screens): optional caption line (text-2), display title, trailing Search IconButton and Avatar 32.
   - `compact` (G2, after 44px of scroll): h 44 + safe-top, centred headline title, same trailing actions.
   - `floating` (over map or media): no bar, only glass IconButtons and **GlassPills** (h 44, pad-x 16, callout-strong, optional icon 20 or chevron 16) at `--float-top`, inset 16.
7. **SearchBar**
   - `island` (G1): h 52, same width and bottom as TabIsland. Search icon 20 (text-2), body input with placeholder "Search or ask" (text-3), trailing clear IconButton S when non-empty. `enterkeyhint="search"`. Focused: sits 8px above the keyboard.
   - `inline`: h 44, fill-1, radius full, for in-page filtering.
8. **MediaCard**
   - Cover + scrim with 16 padding. Top-left Badges. Bottom: title (title-2, 2 lines) and meta (callout, on-media-2, "18:30 · Hall 2"). Optional trailing IconButton S (save).
   - Variants: `hero` 4:5, `wide` 3:2, `compact` 1:1 at 160w with a headline title.
   - Pressed scale .98. No shadow.
   - **HeroCard** (a Today card; up to eight side by side, snapped, the next one's edge in view, dots under them): the screen's one big thing at `--ratio-today` (4:5, 2:3, 3:5 as the screen gets taller), capped at 55% of the app height, dark in both themes. Its words paint with the card, with no entrance delay or wait for artwork; the artwork shrinks to leave the words room. The poster shows whole, never cut, floating (radius sm, `--shadow-float`) over its own copy frosted once (`--frost-filter`); it drifts against the swipe and the page's scroll (scroll timelines, off under reduced motion). Under it the words on a glass plate (`--glass-plate-bg`, the glass border and highlight; paint over the frost, no backdrop filter): the eyebrow, the title, then under a hairline the lockup (Avatar S, name and place, the one primary Button S). Top-left Badge for what is mine ("You're going", friends going). Looks to compare (`lib/ux.ts`): `bleed` the poster edge to edge under a glass island, `stage` the poster whole on a plain surface in the page's theme. No picture: the item's own colour as one calm field (`--scrim-field`) with its 3D emoji large in the middle (the owner's pick, Dec 10). A forum post is its words (title-2, 4 lines), its reactions' count and "Read"; never its author.
9. **ListRow**
   - Min-h 56 (72 with subtitle), pad-x 16, gap 12.
   - Leading: icon 24 (text-2), Avatar 40 or thumb 48 (radius xs).
   - Middle: title (body, 1 line) and subtitle (callout, text-2, up to 2 lines).
   - Trailing: value (callout, text-2), chevron 16 (text-3), Switch (51×31; on = accent track with on-accent knob), Badge or Button S.
   - Inline Switch: `ListRow inline` with `title` and `toggle`, for a section heading. Caption label, gap 8, no padding, intrinsic width, 44pt minimum hit height; the same 51×31 switch in both themes.
   - Hairline separator inset to the text start. Grouped rows sit in a `surface-1` container, radius md. Pressed = fill-1.
10. **PostCard**
    - Flat, padding 16, hairline between posts.
    - Header: Avatar 32, name (callout-strong), "· 2 h" (caption, text-3), topic Badge, trailing more IconButton S.
    - Body: body type, 6-line clamp with "more". Optional media: radius sm, max-h 320.
    - Actions: reply, like, share as icon 20 + caption count, text-2, gap 24. Liked = Fill icon in text-1 (no red).
11. **Sheet** (G3)
    - Top radius lg. Grabber 36×5 in fill-3, 8 from the top.
    - Detents: `peek` 132, `medium` 56%, `large` = full height − safe-top − 12. `--scrim-modal` shows behind medium and large only.
    - Optional header h 56: centred headline title and a close IconButton S `filled`.
    - Body scrolls inside. Sticky CTA footer: padding 16 + safe-bottom, top hairline.
    - Dismiss by dragging >30% or by velocity, by scrim tap, Esc, or the Telegram BackButton.
    - `role="dialog"`, focus trap, focus restored on close.
12. **Menu** (G3)
    - A context menu requires at least two items. One item uses the same trigger as a direct action, with its own icon and accessible name. Zero items hide the trigger.
    - Popover 8 from its trigger, radius md, width 220–280.
    - Rows 44h, pad-x 16: body label with a trailing check or icon 20. Section label is micro, text-3. Hairline dividers. Destructive rows use danger text.
    - Opens with scale .9→1 and fade from the trigger origin in 200ms. More than 7 items → use a Sheet.
13. **Avatar**
    - Circle, 24 / 32 / 40 / 72. Fallback: initials on surface-3, never colour. Inset hairline.
    - Optional status dot 10 with a 2px `bg` ring.
14. **TextField**
    - Single line: h 52, radius sm, fill-1, 1px `border-control`, pad-x 16, body. Label above (caption, text-2, gap 8); helper below (caption).
    - Focus: 1.5px accent border. Error: danger border and helper.
    - `multiline` (composer): no chrome, min-h 120, auto-grow, trailing counter (caption, text-3).
15. **Badge**
    - h 22, pad-x 8, radius full, micro.
    - Variants: `neutral` (fill-2 / text-1), `on-media` (black 50% solid, white text, no blur), `live` (6px danger dot + "Now"; the dot pulses), `count` (min-w 18, accent / on-accent).
16. **Feedback**
    - **Toast:** solid accent / on-accent, min-h 44, radius full, pad-x 16, callout-strong, optional underlined action. Sits above `--island-clearance`. 3s (5s with an action), one at a time.
    - **Skeleton:** the exact shape of the final component, fill-1, shimmer inside.
    - **EmptyState:** icon 32 (text-3), headline, callout (text-2, max-w 280), one secondary Button M; centred at 40% height.

Primitives, not counted: `Icon`, `Cover`, `Glass`, `ParticleField`, `Spinner`.

## 11. Layout rules
- The web app root is `position: fixed; inset: 0; overflow: clip`, with no viewport-unit, screen or JavaScript height and no launch transform. The splash dissolves over the stationary root; safe areas pad its children. Telegram alone keeps its unoccluded keyboard height. Each screen owns one scroll container with `overscroll-behavior: contain`.
- Safe areas come only from `--safe-*` tokens, which merge Telegram and `env()` insets. In-flow content starts at `--safe-top`.
- Every scroll container ends with `padding-bottom: var(--island-clearance)` (island + offset + 16). Nothing tappable may rest under the island.
  During the migration, App owns this padding for legacy `.page.scroll` tabs via `--bottom`: the actual nav height + its safe-area offset + 16. Both shells use the same dock geometry; legacy tail spacers are suppressed.
- Island bottom offset is `max(safe-bottom, 12px)`. With the keyboard open, TabIsland hides and bottom inputs dock 8px above the keyboard (`visualViewport`).
- In Telegram:
  - Call `disableVerticalSwipes()` while a Sheet, the Map or a game is active.
  - Bind the Telegram BackButton to the navigation stack.
  - If Telegram's own Back is visible (non-fullscreen), hide our in-app Back control to avoid duplicates.
- Stack order uses `--z-*` tokens: content < sticky < islands and top controls < scrim < sheet < menu < toast.

## 12. Accessibility
- **Contrast:** text ≥4.5:1 (title-2 and larger ≥3:1), icons and control boundaries ≥3:1. Text on media only within the scrim zone. On thin glass, text-1 and text-2 only.
- **Targets:** ≥44×44, ≥8 apart. Never rely on colour alone; selected state also changes fill or icon weight.
- **Focus:** `--focus-ring` (2px `bg` gap + 2px accent) on `:focus-visible`; never removed.
- **Reduced motion:**
  - Particles show a static poster.
  - Shimmer is static.
  - Sheets and menus use a 120ms fade.
  - No press-scale or parallax.
  - The live dot does not pulse.
- **Reduced transparency:** solid glass fallbacks.
- **Semantics:**
  - Tabs are `tablist` / `tab` with `aria-selected`.
  - Sheet is a `dialog`; Menu is `menu` / `menuitemradio`.
  - Toasts use `aria-live="polite"`.
  - Covers have `alt` text, or `alt=""` when decorative.

## 13. Information architecture
| Place | Contains |
|---|---|
| **Today** (tab 1) | Afisha: today and upcoming events, live now, Games rail. Event → Event sheet. |
| **Map** (tab 2) | Immersive campus map. The island becomes search; Back returns to the previous tab. |
| **Clubs** (tab 3) | Directory, my clubs, club pages (events, posts, about). |
| **Feed** (tab 4) | Forum feed, threads, composer. |
| **Avatar** (top-right of every root screen) | Profile sheet: my events, my clubs, saved, settings (theme, language, notifications), about, report a problem. |
| **Search = Assistant** (Search icon on roots; bottom bar on Map) | One field. Typing gives instant results (events, clubs, places, posts); submitting a question gives an assistant answer. No separate assistant tab or chat screen. |
| **Games** | Hub pushed from the Today rail; no tab. |

## 14. Screens
**Today (Afisha)**
- TopBar `large`: caption "Tue, 14 October", title "Today", Search + Avatar. ParticleField (220h, fading to `bg`) behind the header.
- Date strip of choice Chips (Today, Tomorrow, then 5 days).
- "Now / Soon": one `hero` MediaCard with a `live` Badge when applicable.
- "Later today": ListRows with thumb 48, title, "18:30 · place".
- "Games": rail of `compact` MediaCards.
- "This week": `wide` MediaCards.
- Empty: EmptyState with "See the week". Loading: Skeletons of the same layout.

**Event sheet**
- Sheet opens at `medium` and expands to `large`.
- Cover 16:9 edge-to-edge under the grabber, top scrim only, no text on it.
- Badges, then title-1.
- ListRows: time (adds to calendar), place (opens Map with a pin), organiser (Avatar 24 → club page).
- Description: body, 6-line clamp.
- Sticky footer: primary Button L "Going" (becomes secondary "You are going ✓") plus save and share IconButtons `filled`.

**Clubs**
- TopBar `large`, then SearchBar `inline`, then category Chips.
- "My clubs": rail of Avatar 72 with a caption name, only if the user follows any.
- One `wide` featured MediaCard.
- ListRows at 72h: Avatar 40, name, "category · 240 members", trailing Button S secondary "Join" (turns into a check).

**Club page** (push; TabIsland stays)
- Cover 16:9 with top scrim; TopBar `floating` with Back on the left, share and more on the right.
- Avatar 72 overlaps the cover by 36 at left 16.
- Name (title-1), meta (caption, text-2), about (3 lines + "more").
- Button L full-width "Join" (primary → secondary "You are a member").
- SegmentedControl "Events · Posts · About": ListRows / PostCards / grouped ListRows with contacts.

**Profile** (Sheet `large`, opened from the avatar)
- Header: close button, Avatar 72 centred, name (title-2), "FIT · year 3" (caption, text-2).
- Groups in `fill-1` containers (no glass on glass):
  - My events · My clubs · Saved
  - Theme (value → Menu: System / Dark / Light) · Language · Notifications (Switch)
  - About · Report a problem
  - Log out (danger text)
- Rows use a plain 24 icon, never a tile.

**Feed**
- TopBar `large`; topic Chips, sticky under the compact bar.
- Composer stub row: Avatar 32 + "Write…" in a fill-1 pill, 44h. It opens the composer.
- PostCards; pull-to-refresh with a monochrome Spinner.
- Thread (push): post, then replies indented 44. TabIsland is replaced by a G1 reply bar (h 52, field + send IconButton, selected when non-empty).
- Composer (Sheet `large`):
  - Header: "Cancel" ghost, title, "Publish" primary S (disabled while empty).
  - Topic choice Chips.
  - TextField `multiline`, autofocused.
  - Attachment thumbs: 72, radius xs.
  - Toolbar above the keyboard: image IconButton and counter.

**Map**
- Full-bleed canvas under everything; no TabIsland.
- Top (G2, `--float-top`):
  - Left: Back IconButton `glass`.
  - Centre: floor GlassPill ("3 floor" + chevron → Menu of floors, current one checked).
  - Right: GlassPill "Layers" → Menu.
- "Layers" Menu: Map version (radio rows) · Map theme (Auto / Dark / Light) · Report a problem (→ Sheet with a TextField).
- Bottom: SearchBar `island` only. No other floating buttons.
- Search focus: results Sheet at `large`, places first.
- Selecting a place: pin, then a Sheet at `peek` (name, floor, "Route" primary M) that expands to `medium`. While this Sheet is open, the SearchBar is hidden.
- The map theme follows the app theme unless overridden. Map labels use the type tokens.

**Games**
- Hub (push from Today): TopBar `large` "Games", ParticleField hero, `hero` and `compact` MediaCards with monochrome covers, "Records" ListRows with tabular numbers.
- In-game: full-screen canvas, TabIsland hidden, a single glass close IconButton at top-left. The pause/result view is a Sheet at `medium` with one primary Button. Game art stays monochrome plus content colour.

**Search / Assistant** (full screen, TabIsland hidden)
- SearchBar `island` docked at the bottom, autofocused; Back IconButton at top-left.
- Empty: ParticleField orb (160) at 35% height, 3–5 suggestion Chips, "Recent" ListRows.
- Typing: grouped ListRows (Events, Clubs, Places, Posts) with section titles (callout-strong, text-2).
- Submitted question:
  - It reads as a chat (the owner, Dec 15): the question is my own message, a `fill-2` bubble on the right.
  - The answer is plain body text on `bg`, on the left — no bubble, no coloured avatar.
  - While the answer is on its way, a small monochrome ball turns in its place.
  - Sources are ListRows.
  - Follow-up Chips sit under the answer.
- Errors: inline EmptyState with a retry button.

## 15. Lint rules
Checked in CI by `web/src/ds/lint.test.ts` (part of `npm test`), for now only on `web/src/ds/` (the components and `/kit`);
the scope widens as each screen moves onto the system. The rule numbers below are the ones the check reports. The runtime
rules (one primary per view, no glass on glass, one ParticleField per route, 44×44 targets, axe contrast) are review +
the `/kit` e2e for now.

Tooling: stylelint (+ stylelint-declaration-strict-value), eslint-plugin-svelte, custom AST/grep checks, axe + Playwright.
Scope (target): everything under web/src/ except web/src/ds/tokens.css. "ui/" below = web/src/ds/ (the 16 components + primitives). Tooling today: regex checks in ds/lint.test.ts, no stylelint/eslint.

### Values
1.  No raw colours anywhere: hex, rgb(), hsl(), oklch(), named colours. Allowed keywords: transparent, currentColor, inherit. Use var(--color-*).
2.  No raw lengths (px/rem/em) for margin, padding, gap, inset, width/height of controls, border-radius, border-width. Use var(--space-*|--radius-*|--size-*|--control-*|--hairline…). Allowed literals: 0, 100%, auto, fr, and aspect-ratio via var(--ratio-*).
3.  No font-size, font-weight, line-height, font-family declarations. Only `font: var(--type-*)` plus `letter-spacing: var(--tracking-*)`.
4.  No text-transform: uppercase.
5.  No raw box-shadow / text-shadow / filter: drop-shadow. Only var(--shadow-float|--shadow-thumb|--focus-ring|--glass-highlight).
6.  No gradients except var(--scrim-cover), var(--scrim-cover-top), var(--shimmer-gradient).
7.  No raw z-index; only var(--z-*).
8.  No raw durations/easings; only var(--dur-*) / var(--ease-*). `transition: all` is forbidden; animate transform/opacity only (review for exceptions).
9.  No !important.
10. No `opacity` for text hierarchy; use text-1/2/3. Opacity is allowed only for pressed/disabled tokens and fades.

### Colour policy
11. No blue: any new token whose hue is 180°–280° fails the tokens.css check. No `-webkit-tap-highlight-color` other than transparent; `accent-color` and `::selection` must use var(--color-accent)/fill tokens.
12. --color-danger/success/warning may be used only in `color`, `border-color`, or as the background of an element ≤ var(--dot-status). Never as a container background.
13. No reading Telegram `themeParams` colours or `--tg-theme-*` CSS vars. Only `colorScheme` and the inset/viewport vars (inside tokens.css).
14. No `@media (prefers-color-scheme)` in components; theme is resolved once to `data-theme` on <html>.

### Glass, elevation, effects
15. `backdrop-filter` / `-webkit-backdrop-filter` only inside ui/Glass.svelte. Glass may be imported only by TabIsland, SearchBar(island), TopBar(compact/floating), IconButton(glass), Sheet, Menu, ReplyBar.
16. No Glass rendered inside Sheet or Menu content (no glass on glass) — runtime dev assertion in Glass.svelte.
17. No <canvas>, WebGL, three.js imports outside ui/ParticleField.svelte and the games/ and map/ modules. Max one <ParticleField> per route (dev assertion).
18. Shimmer keyframes exist only in ui/Skeleton.svelte and ui/Cover.svelte; the element must have overflow: hidden and a radius token.
19. No Lottie, confetti, or decorative animation libraries.

### Components
20. No <button>, <input>, <textarea>, <select>, <dialog>, role="button|tab|dialog|menu" outside ui/. Use the system components.
21. No click handlers on non-interactive elements (div/span/img) — svelte/a11y rules as errors.
22. No <a> styled as a button; navigation uses ListRow/MediaCard/Button with `href`.
23. Icons only via ui/Icon.svelte; no direct phosphor imports, inline <svg>, icon fonts, or emoji in UI strings of chrome (labels, tabs, buttons, section titles).
24. No coloured icon containers: Icon's parent may not set a background other than transparent or var(--color-fill-*) (review + grep `Icon` inside elements with background).
25. Images only via ui/Cover.svelte or ui/Avatar.svelte; raw <img> forbidden outside ui/. `alt` is a required prop.
26. Max one `variant="primary"` Button per route view/sheet (dev assertion + review).
27. No component-local variants: props not listed in DESIGN.md §10 (e.g. `color`, `rounded`, `size="xl"`) are rejected by TypeScript unions — no `class`/`style` passthrough on ui/ components except `style:--*` layout vars.
28. No inline `style=""` with colours/sizes in Svelte markup (svelte/no-inline-styles); `style:--custom-prop` only.
29. No Tailwind-style arbitrary values or utility frameworks; scoped Svelte styles + tokens only.

### Layout
30. No 100vh/100dvh/100svh in components; use var(--app-height).
31. No env(safe-area-inset-*) or --tg-* vars outside tokens.css; use var(--safe-*).
32. Every route scroll container must use the ui/Screen.svelte wrapper (applies gutter, --safe-top, --island-clearance). `overflow: auto|scroll` outside ui/ is review-only.
33. No position: fixed outside ui/ (islands, top controls, sheets, toasts own all fixed layers).
34. No body/document scroll; no `window.scrollTo` (use Screen API).

### Accessibility & motion
35. `outline: none|0` forbidden unless the same rule sets box-shadow: var(--focus-ring) on :focus-visible.
36. Playwright check on every route: all interactive elements have a bounding box (incl. pseudo hit area) ≥ 44×44 and ≥ 8px apart.
37. axe contrast check in CI on both themes: zero violations (text 4.5:1, large text and UI 3:1).
38. IconButton and icon-only controls require `aria-label` (TypeScript-required prop).
39. JS-driven animation (springs, rAF, particles, map camera) must read the `reducedMotion` store; a grep check fails on `requestAnimationFrame`/`spring(`/`tweened(` in files that do not import it.
40. No autoplaying video/audio; no animation looping > 5s outside ParticleField, Skeleton, live dot.

### Process
41. New token, component, or variant = PR that updates DESIGN.md + tokens.css first; feature PRs may not touch tokens.css.
42. `/* stylelint-disable */` and `eslint-disable` for rules above require a linked design-approval comment; CI counts them and fails on increase.

## Appendix A: this repo, during the move
- **Two systems for now.** The old screens use `web/src/ui/` and `web/src/ui/tokens.css`. The new system lives in
  `web/src/ds/`; its tokens apply only inside an element with class `ds` (their names overlap the old ones: `--type-body`,
  `--safe-top`, `--gutter`…). A screen moves over by rendering under `.ds`, using only `ds/` components, and joining the
  lint's scope. When the last screen has moved, the `.ds` scope becomes `:root` and `ui/` is deleted.
- **Icons:** the spec names Phosphor; the repo ships Lucide (`@lucide/svelte`, already in every bundle). The `Icon`
  primitive wraps Lucide; "Fill weight" is Lucide's outline filled with `currentColor`. Switching to Phosphor later is a
  change inside `Icon` only.
- **One Back (AGENTS.md hard rule):** Telegram's BackButton (outside Telegram, our Back pill) is the only way out. The
  spec's Back IconButtons (Map, club page, Search) and the Sheet's close button render only where that rule allows (outside
  Telegram, or when §11 says Telegram's Back is hidden); never a second Back beside Telegram's.
- **Motion helper:** reduced motion is read with `calm()` (`web/src/ui/fold.ts`; it also honours the app's power saving).
- **Printed badges and tickets:** `ui/tokens.css` owns their shared strap, slot, shadow, sheen and ticket lighting
  (`--lanyard-*`, `--pass-*`, `--ticket-*-light`). These paints keep the same values in both themes.

## Appendix B: the owner's verdicts the spec doesn't spell out
Quotes and **(owner)** items are his own words; keep them in every design.
- **Anchors he likes:** the lanyard badges (Profile, recruiting cards on Clubs; a club with a badge always shows its REAL
  badge art, never a generated background); the Afisha hero (words on the cover itself, no inner box); the top-right
  context menu's motion (grows from its anchor with a springy overshoot, transform and opacity only); the bottom tab
  bar's Liquid Glass ("gorgeous, juicy"); pure black dark theme; 3D objects with iridescence kept inside the object; the
  pitch site `web/public/pitch.html`.
- **(owner, Dec 23)** One badge on a card, beside the name; the corner never repeats it: every profile card, mine, someone
  else's or shared. My own card's corner is the way to my QR (a drawn key in black glass, never the live code).
- **(owner, Dec 14)** Every screen-name capsule uses an icon and one or two words in ru, kk and en, naming the current screen.
  Names, questions and detailed headings belong in the content. Legacy `Sheet.title` is the capsule name; `heading` is
  the body heading. Legacy `Pane.capsuleTitle` can shorten its body `title`. Live activity and transient busy status
  remain separate capsule modes. `web/src/lib/capsule.test.ts` checks the reviewed screen/title mapping and translations.
- **(owner)** Coloured rounded-square icon tiles: "always childish".
- **(owner)** Muddy blur: a blurred copy of a poster under text. Use a clean dark scrim.
- **(owner)** Eye-searing saturated buttons (the bright blue "Going" button).
- **(owner)** Glow that leaks: only the active card glows, never neighbours peeking in a carousel.
- **(owner)** Gambling or casino looks: chips, points, bets, card tables (a university rule).
- Rainbow gradient text, aurora backgrounds, glass on every card ("too childish").
- Bars pinned to the bottom that eat the screen; actions always visible when rarely needed.
- Tinting a whole screen in the event or club colour. Copying another product's layout.
- Summary sections show about 6 plus "All N"; full lists (search, feed) show everything and keep the scroll position.
- Photos fill their shape (cover); logos and wordmarks stay whole (contain, padded on a neutral surface). No coloured
  status rings around avatars.

## Appendix C: how design work is done here
1. Brief: the goal, the anchors above (with screenshots), keep every function, full freedom on layout. Never "from
   scratch" with no anchor, never a vague "improve it". For a full redo, don't show the old screen.
2. Build only from `web/src/ds/`; a missing piece is added to the system first (§1.7, lint rule 41).
3. Check on REAL content (bright, dark and busy posters, long titles), at 320 px, both themes, enlarged text, reduced
   motion and transparency, screen-reader labels, keyboard focus. Never real people's names, photos or handles in
   screenshots: use the made-up people `server/tools/qa.py` seeds.
4. Fable builds, an Opus critic reviews against this file, Fable fixes, the owner picks from screenshots, an adversarial
   pre-merge review runs. One screen per PR.
