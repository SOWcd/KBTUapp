# KBTU App: the design base (DESIGN.md)
UI words below are English glosses; the app's real strings (ru/kk/en) live in `web/src/lib/i18n/`.
Svelte web app: a Telegram Mini App and an iOS/Android home-screen app. One base every screen stands on: the values in
`web/src/ui/tokens.css`, the materials and helpers in `web/src/ui/base.css`, the parts in `web/src/ui/`. A screen draws
nothing of its own that a part here already draws. Each rule below names the part that does it.

## 1. Principles
1. **Black and white.** Chrome is monochrome: ink on the ground, neutral glass. Colour comes from content (photos,
   covers, a club's badge) and from state (danger, success, warning as text or a dot).
   One exception: a glass piece's lit arc carries a faint hint of split light, red on one shoulder, blue on the other
   (`--glass-glow-*`, owner Dec 30); never a coloured outline or fill.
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
KBTU's build, a client's own in a branded one): only the map's route and the verified ticks wear it. A switch is ink: on, an ink track and a tick in its knob (never told by colour alone). Links,
picked chips, progress and "now" are ink (`--accent-text`, `--accent-soft` read `--text`, `--fill-2`). Printed things (lanyards, tickets, medals, the chessboard) keep their own paint in both themes. The ticket is the same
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
**The style centre.** Every surface that floats over content takes its glass from one place: the recipe is
`base.css .glass`, its only settings are `tokens.css --glass-*`. Change a value there and every bar, menu, alert,
toast and button changes with it. Nothing else declares a backdrop filter or a `--glass-*` value: `lib/design.test.ts`
("one glass") fails a surface that brings its own.

Two strengths, which differ only in how much they hide, and the tile menu's calm ground. All wear the same rim, inner light and lift.

| Strength | For | Why | How |
|---|---|---|---|
| **regular** | What is glanced at, a glyph or a word or two: the tab bar, the top capsule and pills, a sheet's island, floating buttons, toasts, the composer, the map's dock and floors | A blur and a body that let a photo's colour through, never its tone: pale in the light over any photo, dark in the dark (a clearer one went mid grey, owner Jan 2). Glyphs hold 4:1 over pure white and black, with their soft shade (`--glass-ink-shade`) on top | `class="glass glass-pill"` |
| **thick** | What is read, several lines: a context menu, the places panel, an alert, a card over the map, words over a photo | A wide blur and a body that hides about half: as clear as its words allow (main text 4.5:1 over a pure white or black photo), so the colours behind still come through, never a black one as a dark blotch in the light. Its only light is in its top corner: a sheen over the whole body read as grey in the dark and as milk in the light. | `class="glass"`; over a photo add `theme-dark` |
| **calm** | The tile menu, wherever it opens: the web bar's shelf, a screen's tiles (`ui/Menu`), the app's menu in Telegram (`ui/AssistPanel`) | Thick's recipe on the densest body short of solid, the filter adding almost no colour: one calm ground over a bright poster, a dark photo and an empty page. The thin body it had took a poster's colours and smeared them under the words (owner, Dec 27: "look how terrible it all looks"). Words 4.5:1 over pure white and black; a name stands 12 px inside the glass in every language | `class="glass glass-calm"` |

| Also | How |
|---|---|
| The light that follows the phone's tilt, the bloom under a finger | `use:glass` / `use:glass={{ bloom: true }}` (`ui/glass.ts`) |
| A glass button | `ui/Button kind="glass"`, `ui/IconButton` |
| The parts that are glass already | `ui/Nav`, `ui/Capsule`, `ui/StandaloneBar`, `ui/Menu`, `ui/AssistPanel`, `ui/Toast`, `ui/Ask`, `ui/Composer glass` |
| The whole screen dimmed behind one object held up (a ticket, an award) | `class="veil"` on the scrim |

**What stays solid, and why** (one line each):
- **A sheet** (`ui/Sheet`, the map's keypad and ways; the room found is a glass card over the map, thick): it is read at length and scrolls; glass under a list is a full-screen blur redrawn every frame, and a dimmed page through it read as grey mud. Its floating action is glass (`.island.glass`).
- **A full-screen page** (the assistant, Settings, a pane): it is the ground, nothing is behind it to show.
- **Cards, rows, groups, chips, badges, in-flow buttons:** content, not chrome; glass on every card is noise ("too childish").
- **A piece inside glass:** a quiet fill (`base.css` does it), never glass on glass.
- **Anything in a list that scrolls:** no live blur there, the bars over it excepted (measured: `scroll-perf.yml`).
- **A Today card** (`ds/HeroCard`): the poster lies whole on a ground of its own colour (pale in light, deep in dark), the words under it in the page's ink; nothing on the picture, no plate, no frosted copy, no scrim. **The ticket:** drawn glass, no backdrop filter.

- **What makes it glass:** a body over one backdrop filter; light caught at its top (a sheen on a bar, the top corner of a menu), so it is seen on pure black; a thick
  rim bright on the arc that faces the light, its reflection opposite; the light caught inside the edge all round. All
  neutral: no colour of its own.
- **The top row is one material** (`base.css .top-glass`: the capsule, the side pills, the shelf): all clear over a page (a
  tab, a story, a post's comments, a pane, the map: `hideChrome(false, true)`), all solid with no live blur over a dimmed
  one (a sheet's scrim, a dark veil). The pills wear the theme of the screen on top, as the capsule does.
- **The solid fallback:** `--solid` (0 clear … 1 near opaque) is read by every glass body. It goes to 1, and the blur
  off, under power saving and on weak phones (`html.lowfx`, `lib/state/power.svelte.ts`; Telegram's LOW class), with
  the system's Reduce Transparency and Increase Contrast, where there is no backdrop filter, during the theme switch
  and for a moment after the app returns. Telegram on Android draws the top bars, the tile menu and alerts solid. The
  rim and the light stay: they are static paint.
- **Changing the glass:** edit `tokens.css`; `scroll-perf.yml` then measures the scroll on main's code and the branch's
  and uploads every kind of surface as pictures from both (`e2e/glass-snap.spec.ts`): the before/after sheet.

## 7. Motion
Only `transform` and `opacity`, never blur. Things grow out of what was tapped on a spring with a small overshoot,
opacity catches up fast, and they leave quicker than they came.
- **Durations:** `--t-press` 80 · `--t-fast` 120 colour, a leave's fade · `--t-base` 220 small moves · `--t-slow` 380
  sheets, tabs · `--t-spring` 420 what pops.
- **Curves:** `--ease` out · `--ease-in` leaving · `--ease-spring` a settle with no overshoot · `--ease-bounce` 8% overshoot ·
  `--ease-glass` the glass's own spring (3% past, then still): whatever floats and moves, the tab bar's pill, a segmented
  thumb, a bar coming back (`--glide-back`), the top menu's shelf.
- **Press:** every button gives (`base.css`); a glass island swells (`--swell`) in `--t-press` and springs back on
  `--ease-bounce`: the bar's round buttons, the Forum's plus and the top pills alike. **A page's first open:** `.stagger`.
- **The tab bar** (`ui/Nav`): its pill is the press. It is under the finger in the frame the finger comes down, lifted into
  a clear drop, keeps to the finger along the bar and settles on the tab it is let go over; the icon it lands on gives and
  springs back. Let go well off the bar: nothing is chosen.
- **Drop** (`ui/drop.ts`, the owner's pick, Dec 25): the assistant opens as a drop of its own ground out of what was tapped
  (its button, an "Ask AI" row's icon) and gathers back into it on Back; its parts come up as the wave reaches them, a second, fainter ripple behind it.
- **Door** (`lib/state/sheets` `irisOpen`, `irisShut`): a screen opened from a round control or picked in the app's menu (the map, Games, the
  News, the Feed, the anthem) swells out of that button whole, as the menu itself does, solid by the time it
  is half open, a ripple of light crossing it; Back folds it into the button, which catches it (Back mid-way: the same
  frames backwards; a pull or an edge swipe keeps the finger's way). One transform and one opacity, never a clip-path.
  Reduced motion and power saving: a 120 ms fade.
- **Rise** (`ui/rise.ts`, run by `ui/Sheet`): a sheet opened from a card, a row or a cover grows out of it and goes
  back into it. The tap marks its thing (`riseFrom`, `lib/state/sheets`); the sheet starts as that thing (its place,
  its width, cut to its shape, the part marked `data-rise` lying on it) and opens up on the sheet's own clock and
  curve; Back is the same path home from wherever it stands. Transforms alone: the panel's box is the cut and its
  children undo the stretch (no clip-path: the page draws that, late on a slow phone). The thing itself never moves or
  hides, so nothing is on the screen twice. A pull closes down from under the finger; reduced motion, power saving, a
  computer's dialog and a thing no longer on the screen keep the plain rise. A new card that opens a sheet marks
  itself; it gets no flight of its own.
- **A badge that opens** (`ui/Pane grows`): my club's badge on the Clubs tab is the rise for a pushed page: the badge itself
  widens over Studio and gives way to it, the tab under it holds still, and Back folds Studio into the same badge.
- **Split** (`screens/forum/split.ts`): a feed's row that becomes the screen. The feed parts at the row: what is above
  goes up with it and thins out, what is under it goes down with the tab bar as one piece, the new screen is what was
  between. Solid surfaces on one clock; nothing fades over another's words; Back is the same path home on the same curve (never the
  curve run backwards: that creeps, then slams). The post is set in the feed's own type on its screen, so the row and the
  post are one thing the whole way.
- **Swipe to answer** (`ui/swipeReply.ts`, the Forum's answers and an event's questions): as in Telegram, a comment
  follows the finger to the left, an arrow comes in beside it and fills; one light tick where letting go answers, then it
  springs back. It takes only a movement clearly to the left: the scroll, the phone's Back and a text selection go first.
  Under a Forum post it is a second way: the plain "Reply" under the comment, or its menu, answers as well.
- **A talk under the keyboard** (`screens/forum/Thread`): a tap on a comment starts nothing. With the keyboard up, a tap
  over the field or a drag down only puts it away; the words and whom they answer stay. The comment being answered and
  the last ones in sight ride up with the field, on the keyboard's own clock.
- **One movement per transition.** Every part starts in the same frame on one duration and one curve, the tab bar
  included; nothing of the screen before is left for a later frame. What stands on the keyboard (a field's bar, the
  Forum's writing window) is placed by one transform that follows the keyboard, never by a bottom offset beside it.
- Script-driven motion reads the tokens through `ui/motion.ts` and stops under reduced motion and power saving (`calm()`, `ui/fold.ts`).
- **Haptics (Telegram):** `selectionChanged` on a tab, chip or segment; `impact light` on a sheet's detent and where a swipe answers; `notification` on success or error.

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
| A list | `ui/Group` + `ui/Row` | Rows on one rounded surface, the line between them from the title's edge; a caption above (`small`: a quiet 13 px word, for a page of several short groups: Settings), a footnote under the group, never under a row. A settings page: short groups, labels of one line, one line under a group only where its labels do not say it. Menu-like rows 17 px, data rows `dense` 15/600 |
| A section | `ui/Section` | One header everywhere: a 20 px title, a grey count, "All ›" |
| Answer counts | `ui/CountBars` inside `ui/Group` | Ink bars on a quiet track, one scale for the group; every option has its label and count, including zero |
| A card | `ui/Card` | Rich content only (an event, a club, a post): `--surface`, `--r-l`, 20 inside, a hair rim. A list of things is Rows |
| A chip, a segmented switch | `ui/Chip`, `ui/Segmented` | Quiet fills, no rim |
| A field | `ui/Field`, `ui/DateField` | `--field` with `--field-rim`: a quiet fill in the dark, white with a hair edge in the light (grey on the grey ground looks switched off) |
| A sheet | `ui/Sheet` | Solid; its one action floats in a glass island (`.island.glass`) |
| A menu | `ui/Menu` (`ui/menu.ts`) | Glass; grows from what was tapped. More than 7 items: a sheet |
| Preview choices in a menu | `ui/MenuChoices` | One labelled group of preview radio rows, then independent switches; quiet fills inside Menu's glass or the web bar's existing shelf. Words wrap; the viewport scrolls at enlarged text. |
| A question | `ui/Ask` | The glass alert; every destructive action asks here |
| A toast | `ui/Toast` | A glass pill |
| **Nothing here** | `ui/EmptyState` | **One quiet line** (`--text-3`), at most one small quiet button under it. No picture, no icon, no second paragraph. Inside a list: `inline` |
| **It failed** | `ui/EmptyState onretry` | The same line saying why, and "Try again" |
| **Loading** | `ui/Skeleton` | Grey blocks in the shape of what is coming (`rows`, `cards`, `lines`) that breathe slowly, still under power saving. Only where the store has nothing yet: a page never waits for data the app already holds. No spinner on a page; a spinner only inside a button (`loading`) |
| The tab bar, the top capsule, the top pills | `ui/Nav`, `ui/Capsule`, `ui/StandaloneBar` | Glass (§6); the tile menu behind the four dots keeps its layout and opening; its places are the one list of `ui/placeList.ts` (most used first, five at most), the same in every menu. In Telegram on a phone, where Telegram's own buttons hold the top corners, the dots are a round glass button at the tab bar's left end, the twin of the corner button at its right: fixed, never a floating or draggable one |

## 11. Layout
- The web app root is `position: fixed; inset: 0; overflow: clip`, with no viewport-unit, screen or JavaScript height
  and no launch transform. Safe areas pad its children (`--safe-top`, `--safe-bottom`, `--top`). Each screen owns one
  scroll container (`.scroll`) with `overscroll-behavior: contain`.
- **A floating bar's foot** (`--float-bottom`: the tab bar, the map's dock and cards; toasts stand over it): where the
  system keeps a strip for its home line (an iPhone with a home bar, in Safari, the home-screen app or Telegram;
  Android's gesture line) the bar sits in that strip as Apple's own does, 21 px off the screen's edge and 8 clear of
  the line. Where there is no strip (an iPhone with a button, Telegram on Android): 10 px. Over Android's three buttons: 10 px above them.
- Layers: `--z-sticky` < `--z-nav` < `--z-capsule` < `--z-sheet` < `--z-toast` < `--z-ask`.
- **One Back** (AGENTS.md): Telegram's BackButton, or our Back pill outside Telegram, is the only way out.

## 12. Accessibility
Text at least 4.5:1 (22 px and larger 3:1), icons and control edges 3:1. Never colour alone: a picked thing also
changes fill or weight. Reduced motion: no endless loops, 1 ms transitions (`base.css`). Reduced transparency and
increased contrast: solid glass with a visible edge (§6). A control with words has a floor, never a fixed height
(`height: fit-content; min-height: var(--ctl-m)`, a little block padding): at 200% text it grows (`e2e/a11y.spec.ts`). Tabs, dialogs, menus and toasts carry their roles.

## 13. Checks
`web/src/lib/design.test.ts` (one glass: no surface with a blur or a `--glass-*` value of its own; raw sizes and colours outside `ui/` may only go down),
`web/src/ds/lint.test.ts`, the pictures in `web/e2e/snapshots/` (every key screen, both themes) and
`web/e2e/scroll.perf.ts` (a scroll under the glass, the CPU 4x slower: `scroll-perf.yml` measures main's code and
the branch's on every push that changes the glass, records the scroll and takes the glass pictures, §6).

## Appendix A: `web/src/ds/`
A second set of parts; their tokens are the last section of `ui/tokens.css` (one token file), live only inside an element with class `ds`, that the Afisha's Today screen, the
search field and the assistant's chips use (`Button`, `IconButton`, `Badge`, `Cover`, `HeroCard`, `MediaCard`,
`ListGroup`, `ListRow`, `SearchBar`, `Avatar`, `Icon`; all on `/kit`). It holds only what a screen uses and has no
glass of its own (`ds/Glass` is §6's recipe). It is not the base: nothing new goes there, and each of these screens
moves onto `ui/` when it is redone, after which `ds/` is deleted.

## Appendix B: the owner's verdicts
Quotes and **(owner)** items are his own words; keep them in every design.
- **Anchors he likes:** the lanyard badges (Profile, my clubs on top of Clubs; a club with a badge always shows its REAL
  badge art, never a generated background); the Afisha hero (words on the cover itself, no inner box); the top-right
  context menu's motion (grows from its anchor with a springy overshoot, transform and opacity only); the bottom tab
  bar's Liquid Glass ("gorgeous, juicy"); the tile menu behind the four-dots button and the map's opening, as they are; pure black dark theme; 3D objects with iridescence kept inside the object; the
  pitch site `web/public/pitch.html`.
- **(owner, Dec 24)** A profile card's corner is the emblem of the lanyard worn: the school's shield, the organisation's
  avatar, KBTU's mark; on every card, mine too. The way to my QR is a key at the end of the strip under the name (drawn
  black glass, never the live code) and never takes the emblem's place.
- **(owner, Dec 14)** Every screen-name capsule uses an icon and one or two words in ru, kk and en, naming the current screen.
  Names, questions and detailed headings belong in the content. Legacy `Sheet.title` is the capsule name; `heading` is
  the body heading. Legacy `Pane.capsuleTitle` can shorten its body `title`; a pane whose title is the capsule's own
  word draws no heading (the name stands once). Live activity and transient busy status
  remain separate capsule modes. `web/src/lib/capsule.test.ts` checks the reviewed screen/title mapping and translations.
- **(owner)** Coloured rounded-square icon tiles: "always childish".
- **(owner)** Muddy blur: a blurred copy of a poster under text. Use a clean dark scrim.
- **(owner, Dec 24)** An event's poster under a dark block or gradient: on the event's page the picture is whole, with
  nothing over it, and a tap opens it full screen; the title, the time and the place stand under it on the sheet. The
  organisation, save and share too: a poster has words at its own edges. A tall poster gets narrower, never cropped.
- **(owner)** Eye-searing saturated buttons (the bright blue "Going" button).
- **(owner)** The Forum's writing window with a three-way mode switch and a wall of small grey text: "terrible, ugly" (Dec 24).
  Anonymity is one plain toggle; what must be said is one short line, the rest a tap deeper.
- **(owner, Dec 24)** Who signs is the same plain switch with its word wherever words are written, in the field itself
  and in sight before the first tap: a face that flips on a tap was found by nobody. The writing window lives with the
  keyboard: no keyboard, no window (the words stay as a draft); a tap on a tool never takes the keyboard. "Seams are
  plain to see": one movement per transition. No dark pool round a floating button: it reads by its own glass.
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
