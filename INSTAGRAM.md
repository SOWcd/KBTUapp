# Instagram runbook

Operations for the Instagram integrations in KBTU App.
See the [README feature switches](README.md#feature-switches) for configuration references.

## Instagram stories

Off unless `INSTAGRAM_COOKIES` names a readable file. Instagram shows stories (and some posts) only to a signed-in
account, so the bot uses the session of a spare account made for this, never anyone's own: whoever holds the file is
signed in as that account.

1. Make a new Instagram account for the bot: its own email, two-factor on, nothing personal in it. Don't follow
   private accounts with it: the bot shows whatever this account can see. Set its sensitive content control
   (Settings, Content preferences) to the strictest setting: an adult account sees stories Instagram hides from
   others, and the bot would post them to student groups.
2. Export its cookies: in a fresh browser profile or a private window, sign in to it on instagram.com, export the
   cookies of instagram.com in the Netscape `cookies.txt` format with an exporter that runs locally (yt-dlp's FAQ on
   passing cookies names some), and close the window **without signing out** (signing out ends the session the file
   holds). Export instagram.com only: other sites' lines are ignored, and a file over 256 KB is refused.
3. Put it on the server, never in the repo or the image: e.g. `/srv/kbtu-secrets/instagram/cookies.txt`, the folder
   `chmod 700`, the file `chmod 600` (`.gitignore` and `.dockerignore` skip `*cookies*.txt` as a backstop).
4. Mount the folder read-only into the container (Docker: `-v /srv/kbtu-secrets/instagram:/run/secrets/instagram:ro`;
   in Coolify, a directory mount in the app's storage) and set `INSTAGRAM_COOKIES=/run/secrets/instagram/cookies.txt`
   in the app's environment (an absolute path; `../.env` is not read for it).
   A folder, not the file itself: a replaced file then shows up in the container without a redeploy.
5. Check: a story link in a test group gets its video.

The bot reads the file at each story link and never writes it (yt-dlp gets the cookies in memory, never the file: it
would save its jar back into it). The cookies go only to instagram.com's own hosts, over HTTPS, and only to read a
story, or a post for which Instagram sent an anonymous reader to its login page (never a missing, private or
"Restricted" one); the video files are fetched without them, and Telegram never gets a link found with them. Neither
the path nor a cookie is ever logged. Only a story's video: yt-dlp skips photo stories, and highlights are not
supported.

Signed-in reads an hour, so the account reads like a person (`kbtu/tiktok.py`): 60 for all chats together, 15 for
one chat, 5 for one person; a link the session found nothing behind isn't asked again for an hour. Past a cap,
stories wait.

What members can do with it: a story read through the session shows the spare account in that story's viewer list,
so anyone in a group can make the account view anyone's public story by posting its link. And a story's video stays
in the chat, and the bot keeps its Telegram file id (until a restart), so a story can be sent again after it has
expired on Instagram.

- **Rotate** when the log says "the Instagram cookies were signed out" or "hold no session" (at most once an hour),
  and every few months anyway: export again (step 2) and replace the file.
- **Revoke**: in the spare account's settings (Accounts Center, Password and security, Where you're logged in) log
  that session out, or change the password to end every session; delete the file and unset `INSTAGRAM_COOKIES`.
  Story links are then ignored again.

## Clubs' Instagram posts

Off unless `IG_USER_ID` and `IG_TOKEN` are both set. Then every half hour the server asks Meta's Graph API (Business
Discovery) for the latest posts of each club whose links include an Instagram account (`instagram.com/<handle>`, the
club's existing social links), and each new post becomes one of the club's posts in News and on its page: the caption
as the club's own text (its first line the title), the picture (a reel's cover), the post's link as an Instagram
button (`kbtu/instagram.py`). No club signs in anywhere: the app reads through its own account. Only a club's public
**business or creator** account can be read this way; a personal account (or a wrong handle) is asked again a day
later. Nobody is notified; a link taken off the club takes its posts down. Only the club's own media is asked for
(no followers, likes or comments): nothing about people is stored.

What the owner does once:

1. **An Instagram professional account for the app** (Instagram app: Settings, Account type and tools, Switch to
   professional account, Business). It may stay empty; it only reads.
2. **A Facebook Page linked to it**: on facebook.com create a Page for the app, then in the Page's settings (Linked
   accounts, Instagram) connect the account from step 1. Business Discovery works only through an Instagram account
   linked to a Page.
3. **A Meta app**: on developers.facebook.com, My Apps, Create app, use case "Other", type **Business**. Add the
   product **Instagram** with "API setup with Facebook login" (not "with Instagram login": that one has no Business
   Discovery).
4. **Permissions**: `instagram_basic`, `pages_show_list`, `business_management` (Meta may add `pages_read_engagement`
   when it asks for them). In development mode they work at once for the app's own admins, and the app's own account
   is all we use: the token is the owner's, as an admin of the app. If Meta ever asks for **App Review** (Advanced
   Access): the use case is "read the public posts of student clubs' business accounts by their handle through
   Business Discovery and show them in the club's feed in our Telegram Mini App; no user logs in with Facebook";
   attach a screen recording of News showing such a post, and the privacy policy's address
   (`https://kbtu.sow.kz/privacy`). Business verification of the app may be asked for too.
5. **The token**: in Graph API Explorer (developers.facebook.com/tools/explorer) pick the app, "Get User Access Token"
   with the permissions of step 4, and allow the Page and the Instagram account. That token lives an hour; make it a
   long-lived one (60 days):
   `curl "https://graph.facebook.com/v24.0/oauth/access_token?grant_type=fb_exchange_token&client_id=<app id>&client_secret=<app secret>&fb_exchange_token=<short token>"`.
   Better, a **Page token that never expires**: with that long-lived user token,
   `curl "https://graph.facebook.com/v24.0/me/accounts?access_token=<long-lived token>"` lists the Page with its
   own `access_token`; use that one.
6. **The account id**: `curl "https://graph.facebook.com/v24.0/<page id>?fields=instagram_business_account&access_token=<token>"`
   gives `instagram_business_account.id` (digits, starts with 1784...).
7. Set `IG_USER_ID=<that id>` and `IG_TOKEN=<the token>` in the app's environment (Coolify), never in the repo. The
   token goes to graph.facebook.com in a request's body only and is never logged.
8. Check: a club with its Instagram link shows its latest posts in News within half an hour.

Limits: Meta allows the app 200 calls an hour per user (we are one user). A round makes at most 90 calls (one per
club account, sent 50 to a request), the least recently read accounts first, so with more than 90 linked accounts each
is read every hour or so. Usage headers past 80 %, a rate-limit error or a failed request pause the rounds (30 minutes,
doubling up to 12 hours).

- **Rotate** when the log says "IG_TOKEN was refused": make a token again (step 5) and replace `IG_TOKEN`. A user
  token expires after 60 days; a Page token made from a long-lived one doesn't, but a password change or removing
  the app from the Facebook account ends it.
- **Revoke**: remove the app in Facebook's Settings, Business integrations, and unset `IG_TOKEN`. Posts already
  brought in stay; a club's own Head+ can take any of them down in the app.
