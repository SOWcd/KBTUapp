# KBTU App: the design base (DESIGN.md)
UI words below are English glosses; the app's real strings (ru/kk/en) live in `web/src/lib/i18n/`.
Svelte web app: a Telegram Mini App and an iOS/Android home-screen app. One base every screen stands on: the values in
`web/src/ui/tokens.css`, the materials and helpers in `web/src/ui/base.css`, the parts in `web/src/ui/`. A screen draws
nothing of its own that a part here already draws. Each rule below names the part that does it.

## 1. Principles
1. **Black and white.** Chrome is monochrome: ink on the ground, neutral glass. Colour comes from content (photos,
   covers, a club's badge) and from state (danger, success, warning as text or a dot).
2. **Content is solid, chrome floats.** Glass is only for what floats over content (§6). Cards, rows and sheets are solid.
3. **One primary action in sight**: the only ink-filled button on the screen.
4. **Restraint.** Big type, space, hairlines. No coloured icon tiles, no emoji as icons, no decorative gradients, no
   mascots, no ALL CAPS, no pictures where a line of words does (§10 empty states).
5. **Life comes from motion, not colour.** Things grow out of what was tapped; shimmer stays inside its object.
6. **Speed first.** Nothing here may cost a frame: no live blur over or inside a list that scrolls, only `transform`
   and `opacity` move, pictures are lazy.

## 2. Type
One family, Inter (variable; `--font-text`, `--font-display`). Use the composite tokens, `font: var(--type-*)` with its
`--track-*`, or the class of the same step (`base.css .fs-*`). Three weights: 450 text, 600 labels, 700 titles.

| Token | Size / line | Weight | Use |
|---|---|---|---|
| `--type-title` | 28 / 1.1 | 700 | A person's or a club's name in their sheet |
| `--type-section` | 22 / 1.18 | 700 | A sheet's heading |
| `--type-heading` | 20 / 1.2 | 700 | A section's or a group's head (`ui/Section`, `ui/Group`) |
| `--type-row` | 17 / 1.25 | 450 | Menu-like rows, big buttons (`ui/Row`) |
| `--type-body` | 15 / 1.35 | 450 | Reading text, data rows |
| `--type-sub` | 13 / 1.35 | 450 | Meta, footnotes |
| `--type-label` | 13 / 1 | 600 | Chips, small buttons, segmented |
| `--type-cap` | 12 / 1.25 | 600 | Captions |
| `--type-micro` | 11 / 1.2 | 600 | Badges, the rail's tab names |

Titles clamp at 2 lines, meta at 1. Numbers that change use `.num` (tabular). A long word breaks at its soft hyphen or
at the edge. Inputs are 16 px or more (iOS zooms otherwise).

## 3. Colour (dark by default; light on `[data-theme=light]`; a subtree in its own theme: `.theme-dark` / `.theme-light`)
| Token | Use |
|---|---|
| `--bg`, `--bg-raised` | The ground (pure black in the dark), a raised ground |
| `--surface`, `--surface-2`, `--surface-3`, `--surface-solid` | Cards and groups; a step up; thumbs; where a card must hide what is under it |
| `--sheet` | The ground under a sheet's content |
| `--fill`, `--fill-2` | Quiet controls inside content (buttons, chips, inputs); pressed |
| `--text`, `--text-2`, `--text-3` | Primary, secondary, tertiary: each at least 4.5:1 on every surface |
| `--separator`, `--line`, `--line-2` | The 0.5 px line between rows; hair edges |
| `--danger`, `--success`, `--warning` and their `-text` / `-soft` | State: text, a dot, a soft chip. Never a container's fill |
| `--media-*` | On pictures, the same in both themes: the scrim under words, a tag, a hairline |
| `--elev-1…4` | The only shadows: a card's hair rim, a raised control, a glass island, a sheet or a menu |

The primary action is ink: `--text` under `--bg` words (`ui/Button` primary). `--accent` is the brand's colour (blue in
KBTU's build, a client's own in a branded one); old screens still use it for links, picked chips and switches, a redone
screen uses ink. Printed things (lanyards, tickets, medals, the chessboard) keep their own paint in both themes. The ticket is the same
black glass for every club (`--ticket-*`): the event's cover on top, the club named and its logo once, a plain QR.

## 4. Spacing and radii
4-pt grid: `--s-1…10` = 4, 8, 12, 16, 20, 24, 28, 32, 40. The screen's gutter is `--gutter` (16). Between list groups
`--gap-group` (22), between a screen's sections `--s-7` (28), card to card `--s-3` (12), icon to label `--s-2` (8).
A tab page starts at `--page-top` and ends with `--bottom` (the tab bar's clearance); nothing tappable rests under the bar.
Radii: `--r-xs` 8 thumbs, `--r-s` 12 media in posts, `--r-m` 16 fields, `--r-l` 24 cards and groups (`--r-group`), `--r-xl` 28
and `--r-2xl` 34 large glass, `--r-full` buttons, chips, pills, bars. A nested corner is the parent's radius less its padding.
Control heights: `--ctl-l` 50, `--ctl-m` 44, `--ctl-s` 36 (with a 44 px hit area). Rows: `--row-h` 50, `--row-h2` 60, `--row-dense` 44.

## 5. Materials
1. **Floating glass** (§6): what floats over content.
2. **Solid surface**: content. `ui/Card`, `ui/Group`, `ui/Sheet` (`--surface`, `--sheet`; a hair rim, no blur).
3. **Quiet fill**: flat controls inside content (`--fill`): no rim, no shadow.

## 6. Glass
One glass, one set of settings. The recipe is `base.css .glass`; its only settings are `tokens.css --glass-*`; nothing
else in the app declares a backdrop filter for a control (`lib/design.test.ts` counts them; `ds/lint.test.ts` forbids them).

| What | How |
|---|---|
| A bar, an island, a floating button, a toast | `class="glass glass-pill"` (regular: thin, what is behind shows) |
| A menu, an alert, words over a photo | `class="glass"` (thick: near opaque, it is read); over a photo add `theme-dark` |
| The light that follows the phone's tilt, the bloom under a finger | `use:glass` / `use:glass={{ bloom: true }}` (`ui/glass.ts`) |
| A glass button | `ui/Button kind="glass"`, `ui/IconButton` |
| The parts that are glass already | `ui/Nav`, `ui/Capsule`, `ui/StandaloneBar`, `ui/Menu`, `ui/Toast`, `ui/Ask`, `ui/Composer glass` |
| The whole screen dimmed behind one object held up (a ticket, an award) | `class="veil"` on the scrim |

- **What makes it glass:** a thin body over one backdrop filter with a short blur, so what is behind keeps its colour
  and its shapes; a sheen from its top, so the body is seen on pure black; a thick rim bright on the arc that faces
  the light, its reflection opposite; the light caught inside the edge all round and leaving at the foot; a deep
  lift. All neutral: no colour of its own.
- **Readable over anything:** the glass is clear, so a photo stays a photo behind it; every word and glyph on it
  carries its own soft shade (`--glass-ink-shade`, as a subtitle does) and holds over a white photo and over black.
  Thick glass (menus, alerts) is near opaque: it is read.
- **Never:** glass on cards, rows, chips, badges or in-flow buttons; glass inside glass (a piece inside one is a quiet
  fill, `base.css` does it); a sheet of glass (a sheet is solid, its floating actions are glass: `.island.glass`); a
  live blur over or inside a list that scrolls, other than the bars.
- **The light fallback:** `--solid` (0 clear … 1 near opaque) is read by every glass body. It goes to 1, and the blur
  off, under power saving and on weak phones (`html.lowfx`, `lib/state/power.svelte.ts`; Telegram's LOW class), with
  the system's Reduce Transparency and Increase Contrast, where there is no backdrop filter, during the theme switch
  and for a moment after the app returns. The rim and the light stay: they are static paint.
- **The tile menu** (the four dots, the map's menu) keeps the body the owner approved: `--glass-menu*`, the same recipe.
- **The exception:** the Today card's plate (`ds/HeroCard`) is drawn glass over a picture frosted once, no backdrop filter.

## 7. Motion
Only `transform` and `opacity`, never blur. Things grow out of what was tapped on a spring with a small overshoot,
opacity catches up fast, and they leave quicker than they came.
- **Durations:** `--t-press` 80 · `--t-fast` 120 colour, a leave's fade · `--t-base` 220 small moves · `--t-slow` 380
  sheets, tabs · `--t-spring` 420 what pops.
- **Curves:** `--ease` out · `--ease-in` leaving · `--ease-spring` a settle with no overshoot · `--ease-bounce` 8% overshoot.
- **Press:** every button gives (`base.css`); a glass island swells (`--swell`). **A page's first open:** `.stagger`.
- **Drop** (`ui/drop.ts`, the owner's pick, Dec 23): the assistant opens as a drop of its own ground out of what was tapped
  (its button, an "Ask AI" row's icon) and gathers back into it on Back; its parts come up as the wave reaches them.
- **Door** (`ui/door.ts`): a screen opened from a round control comes out of it and folds back into it.
- Script-driven motion reads the tokens through `ui/motion.ts` and stops under reduced motion and power saving (`calm()`, `ui/fold.ts`).
- **Haptics (Telegram):** `selectionChanged` on a tab, chip or segment; `impact light` on a sheet's detent; `notification` on success or error.

## 8. Icons
Lucide through `ui/LucideIcon` (`@lucide/svelte`), `currentColor`, 16 / 20 / 24. An icon never sits in a coloured tile; if
it needs a container, a `--fill` circle. No emoji in chrome. An icon alone has an `aria-label`.

## 9. Pictures
Photos fill their shape (cover); logos and wordmarks stay whole. Words on a picture are white in both themes and stand
on `--media-scrim` (a clean dark scrim, never a blurred copy of the picture). A picture the size of a card has the hair
edge `.media-rim`. No picture: a plain surface with the club's mark, never a coloured gradient. Pictures load lazily and fade in.

## 10. Parts
Shared states: pressed (§7), disabled readable (flat fill, `--text-3`), keyboard focus a ring (`base.css :focus-visible`).
Every control has a 44×44 hit area.

| Need | Part | Rule |
|---|---|---|
| A button | `ui/Button` | `primary` ink, one in sight · `secondary` quiet fill · `destructive` red ink, always confirmed (`ui/Ask`) · `glass` over content · `plain` text. Sizes l / m 44, s 36. Loading keeps its width |
| An icon button | `ui/IconButton` | Round, the same kinds |
| A list | `ui/Group` + `ui/Row` | Rows on one rounded surface, the line between them from the title's edge; a caption above, a footnote under the group, never under a row. Menu-like rows 17 px, data rows `dense` 15/600 |
| A section | `ui/Section` | One header everywhere: a 20 px title, a grey count, "All ›" |
| A card | `ui/Card` | Rich content only (an event, a club, a post): `--surface`, `--r-l`, 20 inside, a hair rim. A list of things is Rows |
| A chip, a segmented switch, a field | `ui/Chip`, `ui/Segmented`, `ui/Field` | Quiet fills, no rim |
| A sheet | `ui/Sheet` | Solid; its one action floats in a glass island (`.island.glass`) |
| A menu | `ui/Menu` (`ui/menu.ts`) | Glass; grows from what was tapped. More than 7 items: a sheet |
| A question | `ui/Ask` | The glass alert; every destructive action asks here |
| A toast | `ui/Toast` | A glass pill |
| **Nothing here** | `ui/EmptyState` | **One quiet line** (`--text-3`), at most one small quiet button under it. No picture, no icon, no second paragraph. Inside a list: `inline` |
| **It failed** | `ui/EmptyState onretry` | The same line saying why, and "Try again" |
| **Loading** | `ui/Skeleton` | Grey blocks in the shape of what is coming (`rows`, `cards`, `lines`) that breathe slowly, still under power saving. Only where the store has nothing yet: a page never waits for data the app already holds. No spinner on a page; a spinner only inside a button (`loading`) |
| The tab bar, the top capsule, the top pills | `ui/Nav`, `ui/Capsule`, `ui/StandaloneBar` | Glass (§6); the tile menu behind the four dots stays as it is |

## 11. Layout
- The web app root is `position: fixed; inset: 0; overflow: clip`, with no viewport-unit, screen or JavaScript height
  and no launch transform. Safe areas pad its children (`--safe-top`, `--safe-bottom`, `--top`). Each screen owns one
  scroll container (`.scroll`) with `overscroll-behavior: contain`.
- Layers: `--z-sticky` < `--z-nav` < `--z-capsule` < `--z-sheet` < `--z-toast` < `--z-ask`.
- **One Back** (AGENTS.md): Telegram's BackButton, or our Back pill outside Telegram, is the only way out.

## 12. Accessibility
Text at least 4.5:1 (22 px and larger 3:1), icons and control edges 3:1. Never colour alone: a picked thing also
changes fill or weight. Reduced motion: no endless loops, 1 ms transitions (`base.css`). Reduced transparency and
increased contrast: solid glass with a visible edge (§6). Tabs, dialogs, menus and toasts carry their roles.

## 13. Checks
`web/src/lib/design.test.ts` (raw sizes, colours and backdrop filters outside `ui/` may only go down),
`web/src/ds/lint.test.ts`, the pictures in `web/e2e/snapshots/` (every key screen, both themes) and
`web/e2e/scroll.perf.ts` (a scroll under the glass, the CPU 4x slower: `scroll-perf.yml` measures main's code and
the branch's on every push that changes the glass, and records the scroll).

## Appendix A: `web/src/ds/`
A second set of tokens and parts, live only inside an element with class `ds`, that the Afisha's Today screen, the
search field and the assistant's chips use (`Button`, `IconButton`, `Badge`, `Cover`, `HeroCard`, `MediaCard`,
`ListGroup`, `ListRow`, `SearchBar`, `Avatar`, `Icon`; all on `/kit`). It holds only what a screen uses and has no
glass of its own (`ds/Glass` is §6's recipe). It is not the base: nothing new goes there, and each of these screens
moves onto `ui/` when it is redone, after which `ds/` is deleted.

## Appendix B: the owner's verdicts
Quotes and **(owner)** items are his own words; keep them in every design.
- **Anchors he likes:** the lanyard badges (Profile, recruiting cards on Clubs; a club with a badge always shows its REAL
  badge art, never a generated background); the Afisha hero (words on the cover itself, no inner box); the top-right
  context menu's motion (grows from its anchor with a springy overshoot, transform and opacity only); the bottom tab
  bar's Liquid Glass ("gorgeous, juicy"); the tile menu behind the four-dots button and the map's opening, as they are; pure black dark theme; 3D objects with iridescence kept inside the object; the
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
- **(owner, Dec 23)** Planets and purple orbs in empty states: one quiet line. The bottom bar going flat grey over a photo.
- Bars pinned to the bottom that eat the screen; actions always visible when rarely needed.
- Tinting a whole screen in the event or club colour. Copying another product's layout.
- Summary sections show about 6 plus "All N"; full lists (search, feed) show everything and keep the scroll position.
- Photos fill their shape (cover); logos and wordmarks stay whole (contain, padded on a neutral surface). No coloured
  status rings around avatars.

## Appendix C: how design work is done here
1. Brief: the goal, the anchors above (with screenshots), keep every function, full freedom on layout. Never "from
   scratch" with no anchor, never a vague "improve it". For a full redo, don't show the old screen.
2. Build only from the parts in §10; a missing piece is added to `web/src/ui/` and to this file first.
3. Check on REAL content (bright, dark and busy posters, long titles), at 320 px, both themes, enlarged text, reduced
   motion and transparency, screen-reader labels, keyboard focus. Never real people's names, photos or handles in
   screenshots: use the made-up people `server/tools/qa.py` seeds.
4. Fable builds, an Opus critic reviews against this file, Fable fixes, the owner picks from screenshots, an adversarial
   pre-merge review runs. One screen per PR.
