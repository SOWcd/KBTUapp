# KBTU App for iPhone

A thin native shell over the production web app (https://kbtu.sow.kz): one `WKWebView`, so every web release reaches
the iPhone with no new build. What the shell adds, because a web page can't do it well on an iPhone (and App Review
guideline 4.2 asks for more than a website in a frame):

| | Where |
| --- | --- |
| **Sign in with Apple** (guideline 4.8), and one account reachable by Telegram or Apple | `AppleSignIn.swift`, server `logic/apple.py` |
| **Notifications** through Apple (APNs): the bot's own messages, sent to the phone instead of a second copy in Telegram | `Push.swift`, server `apns.py` |
| **A native QR scanner** at the door (a half sheet, the result above it) | `Scanner.swift` |
| **A native tab bar** (`UITabBar`, SF Symbols): the web's tabs, titles and dots; a tap switches the web's tab through the bridge, the web's own bar hides (`data-ntabs`) | `WebController.swift`, web `lib/native.ts` `nativeTabs` |
| **A bundled offline screen** when the site can't load (no network, our server down), with **my tickets' QR codes** drawn natively, so the door scans them with no network | `OfflineView.swift`, `Tickets.swift`, web `nativeTickets` |
| **Linking Telegram** in the system's sign-in sheet (`ASWebAuthenticationSession`), back through the server's `/tg-back` | `TelegramLink.swift`, server `logic/apple.py` |
| **Confirming KBTU with Microsoft**, no Telegram needed (guideline 4.2.3), in the same sign-in sheet, back through `/ms.html` | `TelegramLink.swift`, web `LoginSheet.svelte`, server `logic/account/signin.py` |
| **The session in the Keychain** (iOS may clear a web view's storage) | `Keychain.swift`, `WebController.swift` |

The web talks to the shell through a versioned bridge: `window.kbNative = { v, caps }` and
`webkit.messageHandlers.kb.postMessage({ cmd, ... })`, which answers with a promise (`WebController.swift`,
`web/src/lib/native.ts`). The web checks capabilities (`apple`, `push`, `scan`, `tabs`, `tickets`, `tglink`, `mslink`), never the version, and
without the bridge (Telegram, a browser) everything keeps its web way. Bump `WebController.version` with a new
capability.

**The bridge is bound to our domain** (App Store 4.7.2): `WKAppBoundDomains` is `kbtu.sow.kz` (and `t.me`, only for the
news' embedded Telegram posts) with `limitsNavigationsToAppBoundDomains`, so the web view never navigates elsewhere
(other links open in Safari's sheet or their own app, `window.open` never makes a second web view), and the bridge
answers only our site's main frame over https in this one web view. `tglink` opens only `https://oauth.telegram.org`, `mslink` only our own `/ms/go`.

The app is never built on a laptop: `.github/workflows/ios.yml` does it on GitHub's Mac. XcodeGen makes the project from
`project.yml` there; the app icon is drawn from `web/public/favicon.svg`.

The launch screen is the web boot screen's bare ground, no logo (owner, Nov 25): the `Ground` colour (`#F2F2F7` light,
`#000000` dark, the very `#boot` colours in `web/index.html`; change them together), which also lies under the page
until it paints, so the web's own boot screen, a different one each launch, comes up on it with no seam. iOS draws it
in the phone's theme: someone who picked the other one in the app sees the ground change as the page paints.

## One KBTU person, one account

A KBTU Microsoft account confirms one account (`students.ms_oid` is unique), whichever road came first:

- **Telegram first, then the iPhone.** Sign in with Apple makes a guest. "Sign in with Microsoft" opens our `/ms/go` in the
  system's sheet, Microsoft, `/ms.html`, and `kbtuapp://mslink?claim=…` closes the sheet. The server sees that this KBTU
  account exists and offers "Open it here" (whose it is, a masked mail). Yes: the Apple sign-in goes onto that account
  (`ms_join`), this phone is signed in to it, the guest's follows, saved events and blocks come along, its emptied row has no
  way in. Telegram keeps the account and the bot tells it; "Sign out of all browsers" there takes the Apple ID off again.
  Taken off from the phone itself, that phone is signed out too, so it can't stay unseen. The bot's notices stay in Telegram until
  Settings say otherwise.
- **The iPhone first, then Telegram.** The student is confirmed in the app and has no Telegram. Only the phone gives it one:
  Settings → Sign-ins → Link Telegram. Opened the Mini App first? Microsoft there says where to link it, and that empty guest
  gives way when the phone does. A KBTU password alone never moves such an account to a Telegram (it can't tell the owner from a
  thief). Once it has a Telegram, the usual rebind rules hold (`ms_move`: a lost Telegram, one move a month, three days to undo),
  and a move there takes the Apple ID off. Lost the Apple ID with no Telegram, or somebody else confirmed your KBTU account on
  their iPhone: the support, by hand (`admin unlink` frees the KBTU account).

**A forwarded link ties nothing.** The link says, signed, whose account asked and that it was the app. Whoever finishes it,
the one-time claim goes only to the sheet it was finished in, and only the session that asked can use it (15 minutes, once);
any other try deletes it. On Android and a computer the link doesn't open at all (a Mac stops at `/ms.html`), and a session the bot let in less than
ten minutes ago can't ask for one, use one or type the student ID. The page has no "Doesn't open?" release on this road. Refused: an account with rights over other people's data
(`guarded` in `logic/account/signin.py`: staff, DMP, appeals, the help desk, AKO, the volunteers' ledger, clubs that write to
everyone; the move to another Telegram refuses the same), a banned or leaving account, one the bot can't write to (its owner
would never hear of it: Start in the bot first), and one that already has an Apple ID, so a stolen KBTU password never replaces it.
An account from before Microsoft (the ID typed in, or the old portal) is confirmed in Telegram first, then opens here.
Joined, then given such rights: the Apple ID and its sessions end at the next request (`outgrown`); its Telegram links one anew.

## What the account holder does, once

You need the Apple Developer Program (99 USD a year; an organisation account shows the organisation as the seller,
an individual one shows the person's name).

1. **The bundle ID.** developer.apple.com → Certificates, Identifiers & Profiles → Identifiers → **+** → App IDs → App.
   Bundle ID (explicit): `kz.sow.kbtu` (reverse-domain from kbtu.sow.kz, the same as the Android package; it can't
   change after the first upload). Tick **Push Notifications**
   and **Sign In with Apple** (Enable as a primary App ID). If you pick another ID, set it as the repository variable
   `IOS_BUNDLE_ID` (repo → Settings → Secrets and variables → Actions → Variables) and on the server.
2. **The app record.** appstoreconnect.apple.com → Apps → **+** → New App: iOS, name `KBTU App` (if taken, something
   like `KBTU App: Students`), primary language Russian, the bundle ID above, SKU `kbtuapp-ios`, full access.
3. **The App Store Connect API key** (CI signs and uploads with it). App Store Connect → Users and Access →
   Integrations → App Store Connect API → Team Keys → **+**, access **Admin** (Xcode's cloud signing needs it to make
   the distribution certificate). Download the `.p8` (only once). Add repository **secrets** (repo → Settings → Secrets
   and variables → Actions):
   - `ASC_KEY_ID`: the key's ID (10 characters);
   - `ASC_ISSUER_ID`: the Issuer ID above the keys list;
   - `ASC_KEY_P8`: the whole text of the `.p8`, from `-----BEGIN PRIVATE KEY-----` to the end line;
   - `APPLE_TEAM_ID`: developer.apple.com → Account → Membership details → Team ID.
4. **The push key** (the server sends notifications with it, and ends Sign in with Apple when an account is deleted).
   Certificates, Identifiers & Profiles → Keys → **+** → tick **Apple Push Notifications service (APNs)** and **Sign in with
   Apple** (Configure → the bundle ID above) → download the `.p8`. On the server (Coolify) set:
   - `IOS_BUNDLE_ID=kz.sow.kbtu` (turns on Sign in with Apple and push tokens; it must match the app's bundle ID);
   - `APNS_KEY_ID` (the key's ID), `APNS_TEAM_ID` (the Team ID), `APNS_KEY` (the `.p8`'s text; newlines as `\n` are fine).
   Without the `APNS_*` three, Sign in with Apple works, the bot alone sends notifications, and a deletion doesn't end it at
   Apple (set them before the review).
5. **A build.** GitHub → Actions → **iOS** → Run workflow: build `1`, version `1.0`. About 15 minutes; then App Store
   Connect → TestFlight shows the build after Apple's processing. Each next upload needs a higher build number.
   Answer TestFlight's export compliance question once: the app uses only standard HTTPS (`ITSAppUsesNonExemptEncryption`
   is already `NO`).
6. **TestFlight.** TestFlight → Internal Testing → add yourself and the team; install TestFlight on the phone. Check on
   a phone, in both themes: sign in with Telegram, sign in with Apple, link the other one in Settings → Sign-ins, allow
   notifications and get one (e.g. a reminder), the door scanner, sign out and in, kill the app and reopen it (still
   signed in).

## The App Store page

**App Privacy** (App Store Connect → App Privacy). From the privacy policy (`server/kbtu/i18n/legal/privacy.ru.html`);
no tracking, no third-party advertising or analytics SDKs. Data **linked to the user**, purpose **App Functionality**
unless said otherwise:

| Apple's category | What it is here (policy section) |
| --- | --- |
| Contact Info → Name | Telegram and KBTU names, profile (2) |
| Contact Info → Email Address | the KBTU Microsoft login and email (2) |
| Contact Info → Phone Number | optional profile phone, events that ask for it (2, 8) |
| User Content → Photos or Videos | profile photo, Gallery and albums, forum photos, payment receipts (2, 4, 5) |
| User Content → Other User Content | posts, comments, bio, appeals, find-people requests (5, 6) |
| User Content → Customer Support | appeals and questions to a person (6) |
| Identifiers → User ID | Telegram ID, Apple's ID for the app, student number (2) |
| Identifiers → Device ID | the push token (2), declared to be safe |
| Purchases → Purchase History | paid tickets (4) |
| Financial Info → Other Financial Info | Kaspi receipt images with amounts and names (4) |
| Usage Data → Product Interaction | app openings, profile views; also **Analytics** (7) |
| Other Data | the 18+ door mark, timetable, attendance and club records (3) |

Not linked to the user: anonymous feedback, aggregate usage counters. Privacy policy URL:
`https://kbtu.sow.kz/privacy`. Age rating: answer the questionnaire as it is
(user-generated content: yes, moderated, with reports and blocking).

**App Review notes** (App Store Connect → the version → App Review Information). Sign-in required: yes. Paste, adjusted:

> KBTU App is an unofficial student app for Kazakh-British Technical University: events and tickets, clubs, news,
> friends, the class timetable, the campus map. It is also a Telegram Mini App; this iPhone app adds a native tab bar,
> Sign in with Apple, push notifications, a native QR scanner for event check-in, a native offline screen that keeps
> the person's own event tickets (their QR codes) usable with no network, automatic Telegram sign-in through the bot,
> and keeps the session in the Keychain. Content loads from our own server (kbtu.sow.kz); the native
> bridge is limited to that domain.
>
> **Demo account:** at the bottom of the first screen tap **For App Store and Google Play reviewers: sign in with username and password**; username `review`, password
> <the PLAY_DEMO code>. It is a made-up student with tickets, friends, clubs, a timetable and a forum of
> made-up people: everything a verified student sees. What you do stays on the screen only and reaches nobody.
>
> **A real account:** tap **Sign in with Apple** (no other account is needed). It makes a guest account: events, clubs,
> news, the forum, the map and Settings are open to it. Features for verified KBTU students (their own tickets, friends,
> the timetable) are confirmed inside this app with the university's Microsoft account, which reviewers can't have; a screen recording of them is at
> <link to a short video>.
>
> Account deletion: sign in with Apple, then Settings (gear on Profile) → **Delete account**. The screen says it takes
> 7 days, during which the person can change their mind; Sign in with Apple is revoked at once.
> User content: every post and comment has **Report** in its ⋯ menu. A guest blocks an author from the same menu, a student
> also on their profile (⋯ → Block): their signed posts and comments are gone at once. An account made with Apple accepts the
> Terms (no insults or threats) once, before its first post. The forum's posts are screened automatically and by
> moderators. Contact: kbtuapp@sow.kz (Settings → About). The camera scans QR codes at the door; the microphone is for
> voice questions to the assistant. The games and the assistant are the app's own, not third-party mini apps.
> Payments: event tickets are for real-world events, paid to the organising club outside the app (guideline 3.1.3(e)).

The demo account is Google Play's too: turn `PLAY_DEMO` on for the review and off after it (android/README.md). The form
takes any username; the password is the code.

## Known limits and risks

- **Nothing about donations is in this app** (guideline 3.1.1): the server leaves out the number, the supporters and the
  medals for money for its web view (`core.in_ios`), the web hides the page and its links. They stay in Telegram, the browser
  and Android.
- A guest who blocked someone has the toast's Undo; after it, Unblock is on that person's profile, open to students alone.
- **Guideline 5.2.1 (a third party's name):** the name and icon say "KBTU". Apple may ask for the university's
  permission. The app says it is unofficial everywhere; have a letter ready if asked.
- **Guideline 4.2 / 2.5.2:** the native parts above are the app's case; keep them working, and don't let the app
  change its purpose with web releases.
- **Two students are never merged.** A guest made on the iPhone joins its owner's account after Microsoft (above); one with
  tickets of its own, or an account with another Apple ID, is refused. Support can sort out such a person by hand.
- ponytail: `kbtuapp://` isn't a registered scheme, so only the sheet receives the claim. A forwarded link finished on an
  iPhone with a malicious app that did register it could give that app the claim, and the link's sender has the session it
  fits. iOS 17.4's https callback closes that: take it once the app's oldest iOS is 17.4.
- Deleting an account in the app asks Apple's sheet once more for a fresh code and revokes with it (`logic/apple.py`
  `revoke`): no Apple token is ever stored. ponytail: a deletion asked for in Telegram or a browser, or with Apple's sheet
  closed, leaves the app in the person's Apple Account list; to end it there too, keep the refresh token from the sign-in.
- ponytail: Apple's "credential revoked" notice isn't checked at launch; the session just lives out its time.
- Telegram sign-in opens the bot and finishes automatically when the app returns; with no Telegram on the phone, its page in
  the system's sign-in sheet opens instead. Linking Telegram (Settings → Sign-ins)
  opens Telegram's page in the system's sign-in sheet;
  both need a phone check after the first build. The offline screen: turn on Airplane mode with a ticket, kill and
  reopen the app.
- The tab bar is the classic 49 pt `UITabBar` of the iOS 18 SDK (`macos-15` runner); the web's `--nav-h` in the app is
  49 px to match (`tokens.css` `data-ntabs`). A build with the iOS 26 SDK draws Apple's floating bar: check that the
  pages still end above it.
