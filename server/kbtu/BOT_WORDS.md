# When the bot may send someone's words

The rule (AGENTS.md): the bot sends templates with a button into the app, never a user's words. The exceptions, all of them:

(Where they are sent from: the postman in `outbox.py`, private chats in `bot_dm.py`, groups and `/all` in
`bot_groups.py`, the video replies in `bot_video.py`, inline mode in `bot_inline.py`, the channel's comments in `tgc.py`; all through `bot._tg`.)

Two exceptions: a student's own post
to the forum channel (`FORUM_CHANNEL`), published at once as plain text (links, @names
and numbers as typed while the switch `admin forum free` is on, the default; none of them once it is off), signed with the app's name or "Anonymous student" (a poll's options go with it, a line each under
the question, through the same text rules); the AI looks after it is out (`fchannel_post.settle`): a threat, sexual words
about a person or someone's private data is hidden at once and its author told in the app (and by the templates `fch_hidden`, `fch_reply_hidden` once the owner turns on `fchannel_post.HIDDEN_NOTICE`), anything else it
doubts or could not read stays up with a note for the moderators (rude words about a person get none), and nobody checks photos; the author can edit it (`fchannel.edit`: the
same text rules, the bot edits the channel message in place, the signature
unchanged, and the AI looks after) or delete it, a moderator can
take it down, and only the creator can reveal an anonymous author (audit log). The author of an anonymous post may
reply in its comments the same way (`fchan_replies`): plain text or up to four re-encoded photos with a plain-text caption, sent at once, the same AI look after, signed
with the mask mark (`texts.FCH_REPLY_SIGN`), no user id on the row (only through the post), deleted by the author,
taken down from Admin. A subject review (topic `sj:<id>`) opens with the server's line `📚 <the subject's name>` from the catalogue, never typed by anyone; the author's words under it pass the same text rules (the limits count the line), and an edit changes the words only. A build on the Minecraft server (topic `mc`, `FORUM_MC=1`) opens the same way with the server's line `⛏ KBTU SMP · X <n> Y <n> Z <n>` (and the world's name for the Nether or the End), made from three checked numbers, never typed text. A post or a comment written as a club (`fchannel_club.py`, `admin forum clubs`, off by default; whoever may write that club's posts) is signed with the club's name from our
records, never with who wrote it: that stays on the row, for the club's team and the owner in the app. A verified student may also comment under any live post from the app (`fchannel.comment_*`, same
table, same AI look after, same moderators, reports and take-downs): plain text or up to four re-encoded photos with their caption, signed with their short name as a named post is,
or anonymous under a nick of its own for that thread (`🎭 <nick>`, `texts.FCH_COMMENT_NICK`, `fchannel._comment_nick`:
never the post's nick, never the post author's mark `🎭 <post nick> · <"author" in Russian>` (`texts.FCH_REPLY_NICK`), a Telegram name or line posing as either is deleted (`tgc.posing`), never
the account; in the group the name stands in bold on the first line, the words under it; a Reply in the app sends it as a Telegram reply to that comment, whose author, if the comment came from the app, gets the template `fch_comment_reply` with no word of who answered, `fchannel.answered`); the row keeps their user id on `fchan_signed` (an anonymous author's reply never does; an anonymous comment's
id never leaves the server, as an anonymous post's). The author can edit the words or caption after the same AI check
(a refused edit keeps the old words), and the bot edits its message in place under
its current signature (a renamed person or club signs with the new name; a mask keeps its nick). The author can
delete it, and a deleted account's named comments go out of the group. The
owner, Dec 15: "Comments can be left both in the Telegram channel and inside the app; a comment left inside the app is
simply posted by the bot under the same post in the Telegram channel." (The other way is no bot send: a comment written in
the group is kept with its author's Telegram display name for the app's thread, `fchannel.commented`, shown to verified
students alone, its words and re-encoded photos gone after 30 days (`fchannel.tg_words_forget`); its author may delete it from the app, and the bot
deletes it in the group, `fchannel.tg_comment_delete`.) In a group, `/all` (a verified student who Telegram says is in the chat may call if they administer the group or hold a leadership or assigned role in the club that owns the chat, never in a channel's discussion group; it mentions the app's list, whom the bot saw and the chat's members it lists over MTProto as itself, `kbtu/mtbot.py`, kept nowhere, a hidden roster only for an admin's call; their words never become a mention or a link) repeats the caller's own words over each five mentions, in the very chat they wrote them (escaped, short). And a user's own text going back to them alone: a channel comment a moderator restored
(`tgc_back`, to post it again), the title of my own find-people request (`contact_ask`, `ask_hidden`).
The Forum's daily question (`logic/fchannel_question.py`, off until `admin question on`) goes to the forum channel as a
poll post does, once a day: the app's admin's own CLI words, signed `texts.FCH_TEAM_SIGN`; no user's words.
A share card of a forum post live in the channel (`/api/share` kind `fp`, inline mode) quotes its first 160 characters,
escaped, never a signature; inline offers only my own signed posts. A card already sent stays in its chat after a
take-down, as a forward of the channel's post would. Outside the Mini App (a browser, the phone apps) the same card,
built by `/api/share` (`handoff`), waits an hour in `meta` under a one-time secret (`core.share_hold`): the bot sends it
once, in the private chat that opens it (`/start sh_<secret>`), and its "Send to a chat" button offers it in inline mode to
that account alone; no new words. A card anyone may pass on (`PUBLIC_CARDS`: an event, a friend invite, an award, a forum
post) goes to whichever account opens the link first, since Telegram may be on another one than the app; a card that mints
a right or is the person's own only to the account that made it.

Also: in a group, a TikTok, YouTube Shorts or Instagram link is answered with the video file itself, or the post's photos and videos as one album (`TIKTOK=1`, `kbtu/tiktok.py`; an Instagram story's video only with `INSTAGRAM_COOKIES`), no caption, no words of the bot's own.

An admissions applicant's interview reminder (`ako_d1`, `ako_h1`, `kbtu/akosend.py`, only to the chat that tapped their
own `/start ako_…` link) names the program from the org's catalogue (`i18n/ako.json`, never typed by anyone) and has
one URL button: the interview's Microsoft Teams link the org's managers set, accepted only on Microsoft's hosts
(`ako._meet`). No applicant's or manager's words.

Smart Forum notices (`fch_pick_*`, `logic/fchannel_notices.py`, off until `admin forum-notices on`) are fixed templates with one
field, the post's topic from a fixed list (`texts.FCH_TOPICS`): never its words, a name, a mask or a number.

Private forum answers (`FORUM_PLUS`, `logic/fchannel_plus.py`) are app-only, visible only to the post author and
writer. They never enter the bot's public replies, staff queues or AI. Their notification reuses `fch_comments` without
any answer text. The guarantee's helper invitation uses `fch_plus_answer` (post id only); its assistant answer also stays
in the app, clearly labelled, and is never a new exception allowing the bot to send generated or private words.

The outside events' daily notice (`outside_new`, `logic/outside.py`, off until the owner approves its text: `TELL`) names up
to three events by the titles the app's admin published, read from a public page and checked by him; no user's words.

Contribution thanks (`credit_recorded`, `credit_shipped`, `logic/credits.py`, `ENABLE_CREDIT_THANKS`, off until the owner
approves all three languages) quote up to three of the team's own credit lines, in the recipient's language, escaped,
to that contributor alone. Those lines already forbid names, handles, links and identifying details; never the
contributor's submitted words. A silent line (`credit add --quiet`) is excluded from both notices.

An important post's notice and its one reminder (`important_news`, `important_last`, `logic/newsfeed.py`, `IMPORTANT_NEWS`, off until
the owner approves the texts) name the club and the post's title, as `important` and `broadcast` do, to the club's followers only.

The birthday greeting in a chat that asked for it (`kbtu/bday_send.py`, `logic/bday.py`, off until `admin bday on`) is a fixed
template with the KBTU names (`core.short_name`, never a nick) of people who allowed that very chat, and one button; the ready
wishes on a card are the app's own and stay in the app. No user's words.

The iPhone app's notifications (`kbtu/apns.py`) are the same rendered bot message to the same person, sent there
instead of Telegram (never both): they add no words and no exception.

The CSV exports use template captions and go to the requester's private chat with the bot. Attendee exports may contain sign-up answers. A survey's export (`research.export`) goes only to its author and holds the answers given under the consent that names the author, without names, accounts or times. Team log exports include attendance comments for people with current report consent and require the club's `reports` right.

A notice to a list (`admin notice`, creator only, audited) is a fixed template of `texts.NOTICES` whose fields (a place, a
contact handle) are the creator's own CLI words; no user's words. A person listed by @username gets it only while Telegram
(getChat) says the name is still theirs.

The private sign-in reply (`/start login_`) is a template question with the fixed device label (`web_login_ask`) and
one "Yes, it's me" callback button (`wl:`, the attempt's digest, never the nonce): a forwarded link signs nobody in
without that tap. The tap turns it into `web_login`, which tells the person to return to the app where they started
signing in; that screen collects the session by polling. An Apple ID linked from a browser sends
`apple_linked` (a template with a button into the profile) to the account's Telegram.

GPA Quest's notices (`gq_duel`, `gq_clan`, `gq_friend`, `gq_streak`, `logic/gpaquest_notices.py`, off until
`ENABLE_GPAQUEST_NOTICES` and the game's public key): our fixed templates picked by the event's kind, sent when the
game's server signs an event for one of its players who said yes to the sign-in. One field of the game's may stand in
a duel's or a friend's: the other player's in-game name (`from`), plain text, one line, 24 characters at most,
escaped; one with a link, an @handle or an anonymous author's mark is dropped for the template's "a player". No other
word of the game's is ever shown; its screen id (`go`) only rides in the button's start link.
