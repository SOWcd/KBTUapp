"""Numbered changes after the frozen schema.sql baseline."""

BASE = 267


def _whole_words(table: str, most: dict[str, int], sets: str, only: str) -> str:
    """Migration 349: a table's translations (i18n) cut at their limit, often inside a word, end at a whole word."""
    got = {k: f"json_extract(value, '$.{k}')" for k in most}
    cut = {k: f"(length({got[k]}) = {n} AND substr({got[k]}, -1) != '…')" for k, n in most.items()}
    # one long word (a link) has no whole word to end at: cut where it is
    to = ", ".join(f"""'$.{k}', iif({cut[k]}, coalesce(nullif(rtrim(rtrim(substr({got[k]}, 1, {n - 1}), replace(substr({got[k]}, 1, {n - 1}), ' ', '')),
        ' ,.:;-'), ''), substr({got[k]}, 1, {n - 1})) || '…', {got[k]})""" for k, n in most.items())
    return f"""UPDATE {table} SET i18n = (SELECT json_group_object(key, json_replace(value, {to})) FROM json_each(i18n)), {sets}
        WHERE i18n IS NOT NULL AND {only} AND EXISTS (SELECT 1 FROM json_each(i18n) WHERE {" OR ".join(cut.values())});"""


# Append the next (user_version, SQL) step here, starting at BASE + 1.
MIGRATIONS: list[tuple[int, str]] = [
    # certificates an org issues in bulk (logic/certs.py): a template's background (a JPEG, in the row: backed up and
    # gone with it), each run's field layout as it was (a later edit never changes what was issued), one row per
    # certificate; its PDF is drawn again on download, never kept
    (268, """CREATE TABLE IF NOT EXISTS cert_templates (
      id         INTEGER PRIMARY KEY,
      org_id     INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      name       TEXT NOT NULL,
      image      BLOB NOT NULL,
      w          INTEGER NOT NULL,
      h          INTEGER NOT NULL,
      fields     TEXT NOT NULL DEFAULT '[]',        -- JSON: [{key, x, y, size, align, color, bold, width}]
      created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
      created_at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX IF NOT EXISTS cert_templates_by_org ON cert_templates(org_id);
    CREATE TABLE IF NOT EXISTS cert_runs (
      id          INTEGER PRIMARY KEY,
      org_id      INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      template_id INTEGER NOT NULL REFERENCES cert_templates(id),
      fields      TEXT NOT NULL,
      count       INTEGER NOT NULL,
      by          INTEGER REFERENCES users(id) ON DELETE SET NULL,
      at          INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX IF NOT EXISTS cert_runs_by_org ON cert_runs(org_id, at);
    CREATE TABLE IF NOT EXISTS certs (
      id          INTEGER PRIMARY KEY,
      org_id      INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      run_id      INTEGER NOT NULL REFERENCES cert_runs(id) ON DELETE CASCADE,
      template_id INTEGER NOT NULL REFERENCES cert_templates(id),
      code        TEXT NOT NULL UNIQUE,              -- the public /c/<code>
      number      TEXT NOT NULL,
      name        TEXT NOT NULL,
      program     TEXT NOT NULL,
      date        TEXT NOT NULL,                     -- as the list gave it
      revoked_at  INTEGER,
      created_at  INTEGER NOT NULL,
      UNIQUE (org_id, number)
    ) STRICT;
    CREATE INDEX IF NOT EXISTS certs_by_run ON certs(run_id);
    CREATE INDEX IF NOT EXISTS certs_by_org ON certs(org_id, created_at);
    CREATE INDEX IF NOT EXISTS certs_by_template ON certs(template_id);"""),
    # certs is a leaf: rebuilding it cannot cascade into another table. Keep every existing code and id.
    (269, """ALTER TABLE cert_runs ADD COLUMN consent_version TEXT;
    CREATE TABLE certs_new (
      id          INTEGER PRIMARY KEY AUTOINCREMENT,
      org_id      INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      run_id      INTEGER NOT NULL REFERENCES cert_runs(id) ON DELETE CASCADE,
      template_id INTEGER NOT NULL REFERENCES cert_templates(id),
      code        TEXT NOT NULL UNIQUE,
      number      TEXT NOT NULL,
      name        TEXT NOT NULL,
      program     TEXT NOT NULL,
      date        TEXT NOT NULL,
      revoked_at  INTEGER,
      created_at  INTEGER NOT NULL,
      UNIQUE (org_id, number)
    ) STRICT;
    INSERT INTO certs_new SELECT * FROM certs;
    DROP TABLE certs;
    ALTER TABLE certs_new RENAME TO certs;
    -- Even if old cert IDs were deleted, none exceeded the number of certificates ever issued.
    INSERT INTO sqlite_sequence (name, seq) SELECT 'certs', 0
      WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence WHERE name = 'certs');
    UPDATE sqlite_sequence SET seq = MAX(seq, (SELECT COALESCE(SUM(count), 0) FROM cert_runs)) WHERE name = 'certs';
    CREATE INDEX certs_by_run ON certs(run_id);
    CREATE INDEX certs_by_org ON certs(org_id, created_at);
    CREATE INDEX certs_by_template ON certs(template_id);"""),
    # Account-level acceptance also covers guests and rows with a staff or admin admission marker.
    (270, """ALTER TABLE users ADD COLUMN policy_version TEXT;
    ALTER TABLE users ADD COLUMN policy_at INTEGER;"""),
    # When an event really ended (logic/evend.py): checked-in guests asked at ends_at, their answers; two yeses set it
    (271, """ALTER TABLE events ADD COLUMN ended_at INTEGER;
    CREATE TABLE end_asks (
      event_id    INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
      user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      asked_at    INTEGER NOT NULL,
      answer      TEXT CHECK (answer IN ('y', 'n')),
      answered_at INTEGER,
      PRIMARY KEY (event_id, user_id)
    ) STRICT;
    CREATE INDEX end_asks_by_user ON end_asks(user_id, asked_at);"""),
    # People of the app ask first: the name the team typed for a Telegram id with no account (credits.name) is no
    # longer shown or written, and its owner never said yes to it: emptied, not kept until an account that may never come
    (272, "UPDATE credits SET name = NULL WHERE name IS NOT NULL;"),
    # The Android app's Web Push subscriptions beside the iPhone's tokens (webpush.py); 'fcm' was never written.
    # push_devices is a leaf: rebuilding it cannot cascade into another table
    (273, """CREATE TABLE push_devices_new (
      token TEXT PRIMARY KEY,
      session BLOB NOT NULL REFERENCES web_sessions(digest) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      consent TEXT NOT NULL,
      created_at INTEGER NOT NULL,
      provider TEXT NOT NULL DEFAULT 'apns' CHECK (provider IN ('apns', 'webpush')),
      dead_at INTEGER
    ) STRICT;
    INSERT INTO push_devices_new (token, session, user_id, consent, created_at, provider, dead_at)
      SELECT token, session, user_id, consent, created_at, provider, dead_at FROM push_devices WHERE provider = 'apns';
    DROP TABLE push_devices;
    ALTER TABLE push_devices_new RENAME TO push_devices;
    CREATE INDEX push_devices_session ON push_devices(session);
    CREATE INDEX push_devices_user ON push_devices(user_id);"""),
    # "Show me in the leaderboard" (Settings, Privacy): the app-wide streak board leaves out who turned it off
    # (medals.board). Whoever already keeps where they go from friends (show_going off) starts hidden here too
    (274, """ALTER TABLE users ADD COLUMN show_board INTEGER NOT NULL DEFAULT 1;
    UPDATE users SET show_board = 0 WHERE show_going = 0;"""),
    # An announcement forwarded to the bot (logic/fwdev.py): each post looked at once (its channel and message, else its
    # text's hash; never the text), whose it became and the draft; the sender's rows count toward their day's cap
    (275, """CREATE TABLE fwd_events (
      key      TEXT PRIMARY KEY,
      user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      org_id   INTEGER REFERENCES orgs(id) ON DELETE CASCADE,
      event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,
      at       INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX fwd_events_user ON fwd_events(user_id, at);
    CREATE INDEX fwd_events_event ON fwd_events(event_id);"""),
    # Plans found in a club's own group (logic/groupev.py): each draft and where it came from (the message's t.me link,
    # never its text or author), and each model look for the org's daily cap (kept a day)
    (276, """CREATE TABLE group_events (
      event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
      org_id   INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      link     TEXT,
      at       INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX group_events_org ON group_events(org_id);
    CREATE TABLE group_looks (
      id     INTEGER PRIMARY KEY,
      org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      at     INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX group_looks_org ON group_looks(org_id, at);"""),
    # Career recommendations keep the chosen programmes and their consent.
    (277, """CREATE TABLE career_people (
      user_id INTEGER NOT NULL PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL
    ) STRICT;
    CREATE TABLE career_tracks (
      user_id INTEGER NOT NULL REFERENCES career_people(user_id) ON DELETE CASCADE,
      track TEXT NOT NULL,
      PRIMARY KEY(user_id, track)
    ) STRICT;
    CREATE INDEX career_tracks_by_track ON career_tracks(track, user_id);"""),
    # A CV is a private attachment to one pending friend request, with its own consent.
    (278, """ALTER TABLE friend_requests ADD COLUMN cv_shared INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE friend_request_cvs (
      from_id INTEGER NOT NULL,
      to_id INTEGER NOT NULL,
      document TEXT NOT NULL,
      consent TEXT NOT NULL,
      expires_at INTEGER NOT NULL,
      PRIMARY KEY(from_id, to_id),
      FOREIGN KEY(from_id, to_id) REFERENCES friend_requests(from_id, to_id) ON DELETE CASCADE
    ) STRICT;
    CREATE INDEX friend_request_cvs_expiry ON friend_request_cvs(expires_at);
    CREATE TRIGGER friend_request_cv_done AFTER UPDATE OF status ON friend_requests WHEN NEW.status != 'pending'
    BEGIN
      DELETE FROM friend_request_cvs WHERE from_id = NEW.from_id AND to_id = NEW.to_id;
    END;"""),
    # A bot sign-in's nonce and browser binding are hashed; spent attempts count toward the five-minute IP cap.
    (279, """CREATE TABLE web_bot_logins (
      digest BLOB PRIMARY KEY,
      browser BLOB,
      ip BLOB NOT NULL,
      created_at INTEGER NOT NULL,
      tg_id INTEGER,
      profile TEXT
    ) STRICT;
    CREATE INDEX web_bot_logins_ip ON web_bot_logins(ip, created_at);
    CREATE INDEX web_bot_logins_age ON web_bot_logins(created_at);
    CREATE INDEX web_bot_logins_tg ON web_bot_logins(tg_id);
    CREATE TRIGGER web_bot_logins_revoke AFTER UPDATE OF banned_at, tg_id ON users
      WHEN new.banned_at IS NOT NULL OR old.tg_id != new.tg_id BEGIN
        DELETE FROM web_bot_logins WHERE tg_id = old.tg_id;
      END;"""),
    # Chess ratings outlive recent games. Erasing a player cascades to their invitations and matches.
    (280, """CREATE TABLE chess_players (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      consent TEXT NOT NULL,
      joined_at INTEGER NOT NULL,
      rating INTEGER NOT NULL DEFAULT 800,
      played INTEGER NOT NULL DEFAULT 0,
      search_until INTEGER,
      active_game INTEGER REFERENCES chess_games(id) ON DELETE SET NULL
    ) STRICT;
    CREATE TABLE chess_games (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      white_id INTEGER NOT NULL REFERENCES chess_players(user_id) ON DELETE CASCADE,
      black_id INTEGER NOT NULL REFERENCES chess_players(user_id) ON DELETE CASCADE,
      ranked INTEGER NOT NULL CHECK (ranked IN (0, 1)),
      fen TEXT NOT NULL,
      ply INTEGER NOT NULL DEFAULT 0,
      version INTEGER NOT NULL DEFAULT 1,
      white_ms INTEGER NOT NULL,
      black_ms INTEGER NOT NULL,
      deadline INTEGER NOT NULL,
      draw_by TEXT CHECK (draw_by IN ('w', 'b')),
      result TEXT CHECK (result IN ('w', 'b', 'draw', 'aborted')),
      reason TEXT,
      started_at INTEGER NOT NULL,
      ended_at INTEGER,
      white_rating INTEGER NOT NULL,
      black_rating INTEGER NOT NULL,
      white_delta INTEGER
    ) STRICT;
    CREATE TABLE chess_moves (
      game_id INTEGER NOT NULL REFERENCES chess_games(id) ON DELETE CASCADE,
      ply INTEGER NOT NULL,
      move TEXT NOT NULL,
      position TEXT NOT NULL,
      PRIMARY KEY(game_id, ply)
    ) STRICT;
    CREATE TABLE chess_invites (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      from_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      to_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL,
      status TEXT NOT NULL CHECK (status IN ('pending', 'closed'))
    ) STRICT;
    CREATE TABLE chess_invite_limits (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX chess_invite_limits_by_user ON chess_invite_limits(user_id, at);
    CREATE INDEX chess_invite_limits_expiry ON chess_invite_limits(at);
    CREATE INDEX chess_players_active ON chess_players(active_game);
    CREATE INDEX chess_players_search ON chess_players(search_until) WHERE search_until IS NOT NULL;
    CREATE INDEX chess_players_rating ON chess_players(rating DESC, played DESC, user_id) WHERE played > 0;
    CREATE INDEX chess_games_white ON chess_games(white_id, id DESC);
    CREATE INDEX chess_games_black ON chess_games(black_id, id DESC);
    CREATE INDEX chess_games_due ON chess_games(deadline) WHERE ended_at IS NULL;
    CREATE INDEX chess_games_ended ON chess_games(ended_at);
    CREATE INDEX chess_moves_position ON chess_moves(game_id, position);
    CREATE INDEX chess_invites_to ON chess_invites(to_id, status, at);
    CREATE INDEX chess_invites_from ON chess_invites(from_id, at);"""),
    # Save each player's chosen board on the match so replays keep both themes.
    (281, """ALTER TABLE chess_players ADD COLUMN board_theme TEXT NOT NULL DEFAULT 'sage'
        CHECK (board_theme IN ('sage', 'slate', 'larpers'));
    ALTER TABLE chess_games ADD COLUMN white_theme TEXT NOT NULL DEFAULT 'sage'
        CHECK (white_theme IN ('sage', 'slate', 'larpers'));
    ALTER TABLE chess_games ADD COLUMN black_theme TEXT NOT NULL DEFAULT 'sage'
        CHECK (black_theme IN ('sage', 'slate', 'larpers'));"""),
    # Existing games and invitations keep their original 5+3 clocks.
    (282, """ALTER TABLE chess_players ADD COLUMN search_control TEXT NOT NULL DEFAULT '5+3';
    ALTER TABLE chess_games ADD COLUMN time_control TEXT NOT NULL DEFAULT '5+3';
    ALTER TABLE chess_invites ADD COLUMN time_control TEXT NOT NULL DEFAULT '5+3';"""),
    # Recover ratings by clock from retained results. Older, pruned results stay with the original blitz ladder.
    (283, """CREATE TABLE chess_ratings (
      user_id INTEGER NOT NULL REFERENCES chess_players(user_id) ON DELETE CASCADE,
      mode TEXT NOT NULL CHECK (mode IN ('bullet', 'blitz', 'rapid')),
      rating INTEGER NOT NULL,
      played INTEGER NOT NULL,
      PRIMARY KEY(user_id, mode)
    ) STRICT;
    CREATE INDEX chess_ratings_standings ON chess_ratings(mode, rating DESC, played DESC, user_id) WHERE played > 0;
    ALTER TABLE chess_games ADD COLUMN rating_mode TEXT NOT NULL DEFAULT 'blitz'
      CHECK (rating_mode IN ('bullet', 'blitz', 'rapid'));
    WITH clocks AS (
      SELECT id, CAST(substr(time_control, 1, instr(time_control, '+') - 1) AS INTEGER) * 60
        + CAST(substr(time_control, instr(time_control, '+') + 1) AS INTEGER) * 40 AS seconds
      FROM chess_games WHERE ranked = 1
    )
    UPDATE chess_games SET rating_mode = CASE WHEN clocks.seconds < 180 THEN 'bullet' ELSE 'rapid' END
    FROM clocks WHERE chess_games.id = clocks.id AND (clocks.seconds < 180 OR clocks.seconds >= 600);
    WITH results AS (
      SELECT white_id AS user_id, rating_mode, white_delta AS delta FROM chess_games
      WHERE ranked = 1 AND rating_mode != 'blitz' AND white_delta IS NOT NULL
      UNION ALL
      SELECT black_id, rating_mode, -white_delta FROM chess_games
      WHERE ranked = 1 AND rating_mode != 'blitz' AND white_delta IS NOT NULL
    )
    INSERT INTO chess_ratings (user_id, mode, rating, played)
    SELECT user_id, rating_mode, 800 + SUM(delta), COUNT(*) FROM results GROUP BY user_id, rating_mode;
    WITH recovered AS (
      SELECT user_id, SUM(rating - 800) AS delta, SUM(played) AS played FROM chess_ratings GROUP BY user_id
    )
    INSERT INTO chess_ratings (user_id, mode, rating, played)
    SELECT p.user_id, 'blitz', p.rating - COALESCE(r.delta, 0), p.played - COALESCE(r.played, 0)
    FROM chess_players p LEFT JOIN recovered r ON r.user_id = p.user_id WHERE p.played > COALESCE(r.played, 0);
    UPDATE chess_games AS g SET
      white_rating = COALESCE((SELECT rating FROM chess_ratings WHERE user_id = g.white_id AND mode = g.rating_mode), 800),
      black_rating = COALESCE((SELECT rating FROM chess_ratings WHERE user_id = g.black_id AND mode = g.rating_mode), 800),
      version = version + 1
    WHERE ranked = 1 AND result IS NULL;
    DROP INDEX chess_players_rating;
    ALTER TABLE chess_players DROP COLUMN rating;
    ALTER TABLE chess_players DROP COLUMN played;"""),
    # Tables no code reads: the call admins' list (gone with #522) and the campus map's editor copy (the map is
    # kbtu/map_graph.json now). Neither has a child table.
    (284, """DROP TABLE chat_call_admins;
    DROP TABLE map_graph;"""),
    (285, """ALTER TABLE chess_invites ADD COLUMN ranked INTEGER NOT NULL DEFAULT 0 CHECK (ranked IN (0, 1));
    CREATE TABLE chess_invite_mutes (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      from_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      PRIMARY KEY(user_id, from_id),
      CHECK (user_id != from_id)
    ) STRICT;
    CREATE INDEX chess_invite_mutes_sender ON chess_invite_mutes(from_id);
    ALTER TABLE chess_invite_limits ADD COLUMN to_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
    CREATE INDEX chess_invite_limits_pair ON chess_invite_limits(user_id, to_id, at);
    CREATE INDEX chess_invite_limits_recipient ON chess_invite_limits(to_id);"""),
    # The old forum (threads, their replies and joins): no route since the forum channel took over, and production
    # holds no rows. Children first. reports' CHECK still lists 'thread' and 'reply' (a CHECK can't be altered).
    (286, """DROP TABLE thread_joins;
    DROP TABLE thread_replies;
    DROP TABLE threads;"""),
    # SQLite STRICT has no DATE type: an ISO date, checked again with age at the API boundary.
    (287, """ALTER TABLE users ADD COLUMN birth_date TEXT CHECK (birth_date IS NULL OR
      (length(birth_date) = 10 AND birth_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
       AND date(birth_date, '+0 days') IS NOT NULL AND date(birth_date, '+0 days') = birth_date));
    ALTER TABLE users ADD COLUMN birth_date_consent_at INTEGER;
    ALTER TABLE users ADD COLUMN birthday_notify INTEGER NOT NULL DEFAULT 0 CHECK (birthday_notify IN (0, 1));"""),
    # Opens of the links a person shared (account.refer): a running count on the sharer, and today's opens to count
    # each opener once per link per day (the nightly sweep drops older days: who opened whose link isn't kept on).
    (288, """ALTER TABLE users ADD COLUMN link_opens INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE link_opens (
      sharer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      opener_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      day INTEGER NOT NULL,
      link TEXT NOT NULL,
      PRIMARY KEY (sharer_id, opener_id, day, link)
    ) STRICT;
    CREATE INDEX link_opens_opener ON link_opens(opener_id);"""),
    # App-open feeds and staff counters, and event check-in: index the filtered rows only.
    # The small credit-team ordering index keeps its join from walking every user.
    (289, """CREATE INDEX chats_by_status ON chats(status);
    CREATE INDEX gallery_standalone ON gallery_photos(file_id) WHERE event_id IS NULL;
    CREATE INDEX event_guests_by_username ON event_guests(username) WHERE username IS NOT NULL;
    CREATE INDEX tgc_comments_by_author ON tgc_comments(author_id) WHERE shown = 0 AND status IN ('deleted', 'restored');
    CREATE INDEX tgc_comments_pending ON tgc_comments(id) WHERE status IN ('open', 'queued') OR review = 1;
    CREATE INDEX fchan_replies_by_status ON fchan_replies(status);
    CREATE INDEX santa_msgs_reported ON santa_msgs(done_at) WHERE text IS NULL;
    CREATE INDEX blocks_by_blocked ON blocks(blocked_id);
    CREATE INDEX users_by_seen ON users(seen_at);
    CREATE INDEX users_by_created ON users(created_at);
    CREATE INDEX students_by_verified ON students(verified_at);
    CREATE INDEX students_staff ON students(user_id) WHERE student_id GLOB 'staff*' OR consent_version = 'staff';
    CREATE INDEX door_guests_by_event ON door_guests(event_id);
    CREATE INDEX credits_by_shipped ON credits(shipped_on) WHERE shipped_on IS NOT NULL;
    CREATE INDEX credit_team_by_added ON credit_team(added_at);
    CREATE INDEX vol_people_by_org ON vol_people(org_id);
    CREATE INDEX vol_meets_by_org ON vol_meets(org_id);
    CREATE INDEX org_invites_live_team ON org_invites(org_id) WHERE multi = 1 AND revoked_at IS NULL;
    CREATE INDEX reports_open_by_target ON reports(target, target_id) WHERE status = 'open';
    CREATE INDEX questions_by_round ON round_questions(round_id);
    CREATE INDEX club_applications_queue ON club_applications((status = 'pending') DESC, COALESCE(decided_at, created_at) DESC);
    CREATE INDEX official_requests_pending ON official_requests(id) WHERE status = 'pending';
    CREATE INDEX roster_toasts_by_user ON roster_toasts(user_id);
    CREATE INDEX roster_claimed ON roster_pending(id) WHERE claimed_by IS NOT NULL;
    CREATE INDEX qr_hand_marks_by_who ON qr_hand_marks(who);
    CREATE INDEX qr_marks_pending_user ON qr_marks(user_id) WHERE done_at IS NULL;
    CREATE INDEX qr_helpers_by_user ON qr_helpers(user_id);
    CREATE INDEX qr_screens_by_created ON qr_screens(created_at);
    CREATE INDEX qr_sessions_club_day ON qr_sessions(org_id, created_at) WHERE event_id IS NULL AND crew_event_id IS NULL;
    CREATE INDEX qr_sessions_by_ended ON qr_sessions(ended_at, started_at);"""),
    (290, """ALTER TABLE chess_invites ADD COLUMN via_search INTEGER NOT NULL DEFAULT 0 CHECK (via_search IN (0, 1));"""),
    (291, """CREATE TABLE chess_search_attempts (
      viewer_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX chess_search_attempts_by_viewer ON chess_search_attempts(viewer_id, at);
    ALTER TABLE chess_invite_limits ADD COLUMN declined_at INTEGER;"""),
    (292, """CREATE TABLE profile_suggestions (  -- an organizer's guest list has these for someone: suggestions until that person says yes (logic/phonesuggest.py)
      id INTEGER PRIMARY KEY,
      student_id TEXT,
      username TEXT,                                  -- Telegram's, lowercase, only without a student ID
      first_name TEXT NOT NULL,                       -- the list's name: a row is shown only to an account of the same name
      last_name TEXT NOT NULL,
      phone TEXT,                                     -- +7XXXXXXXXXX
      school TEXT,                                    -- a school org's name, as students.school keeps it
      course INTEGER CHECK (course BETWEEN 1 AND 6),
      event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
      created_at INTEGER NOT NULL,
      CHECK (student_id IS NOT NULL OR username IS NOT NULL),
      CHECK (phone IS NOT NULL OR school IS NOT NULL OR course IS NOT NULL)
    ) STRICT;
    CREATE INDEX profile_suggestions_by_sid ON profile_suggestions(student_id);
    CREATE INDEX profile_suggestions_by_username ON profile_suggestions(username);
    CREATE INDEX profile_suggestions_by_event ON profile_suggestions(event_id);
    CREATE TABLE suggestion_consents (  -- a row per yes, never rewritten
      id INTEGER PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,  -- whose guest list it was
      fields TEXT NOT NULL,                           -- JSON: which of phone, school, course the yes saved (names, not values)
      at INTEGER NOT NULL) STRICT;
    CREATE INDEX suggestion_consents_by_user ON suggestion_consents(user_id);
    CREATE INDEX suggestion_consents_by_event ON suggestion_consents(event_id);"""),
    (293, """ALTER TABLE qr_sessions ADD COLUMN roll INTEGER NOT NULL DEFAULT 0;  -- 1: a roll call (roll.py), the one-button session
    ALTER TABLE qr_sessions ADD COLUMN roll_event_id INTEGER REFERENCES events(id) ON DELETE SET NULL;  -- its title and first list came from this event; never its door
    ALTER TABLE qr_marks ADD COLUMN list_key TEXT;  -- the list's row (qr_expected.door_key) this scan is: matched at the scan or by the organizer's tap
    CREATE INDEX qr_sessions_roll ON qr_sessions(org_id) WHERE roll = 1 AND ended_at IS NULL;"""),
    (294, """CREATE TABLE member_list (  -- the organiser's members not yet confirmed (logic/memberlist.py); a confirmed row moves to students
      email TEXT PRIMARY KEY,                         -- lowercase; the one-time code goes here
      member_id TEXT NOT NULL UNIQUE,                 -- the organiser's ID for them; the e-mail when the list has none
      first_name TEXT NOT NULL,
      last_name TEXT NOT NULL,
      loaded_at INTEGER NOT NULL) STRICT;
    CREATE TABLE member_codes (  -- a row per code asked for: the day's caps count them, the newest is the one that works
      id INTEGER PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      email TEXT NOT NULL,
      code_hash TEXT NOT NULL,                        -- empty: nothing was sent (not on the list, or the address's cap)
      tries INTEGER NOT NULL DEFAULT 0,
      sent_at INTEGER NOT NULL) STRICT;
    CREATE INDEX member_codes_by_user ON member_codes(user_id, sent_at);
    CREATE INDEX member_codes_by_email ON member_codes(email, sent_at);"""),
    (295, """ALTER TABLE chess_games ADD COLUMN w_draw_ply INTEGER;  -- the ply of white's last draw offer: one per DRAW_GAP plies
    ALTER TABLE chess_games ADD COLUMN b_draw_ply INTEGER;"""),
    # a list import looks each row up: without these, every row walked the whole table (4000 rows: 2-4 s under the write lock)
    (296, """CREATE INDEX students_by_email ON students(lower(email));  -- the member list, the freshmen lists, the roster
    CREATE INDEX prefill_by_sid ON prefill(student_id);  -- the freshmen lists: an ID another mail already holds
    CREATE INDEX event_guests_by_name ON event_guests(event_id, name);  -- a guest list by name: Studio's sheet, guest-names"""),
    (297, """CREATE TABLE tt_accounts (  -- a club's TikTok profile among its links (tiktokfeed.py)
      org_id     INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      handle     TEXT NOT NULL,                       -- lowercase, no @
      tt_id      TEXT,                                -- the handle once its posts were read; NULL: no such profile (yet)
      seen_until INTEGER,
      checked_at INTEGER NOT NULL,
      PRIMARY KEY (org_id, handle)) STRICT;
    CREATE TABLE tt_videos (
      video_id     TEXT PRIMARY KEY,
      org_id       INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      handle       TEXT NOT NULL,
      post_id      INTEGER REFERENCES posts(id) ON DELETE SET NULL,
      published_at INTEGER NOT NULL) STRICT;
    CREATE INDEX tt_videos_by_org ON tt_videos(org_id, handle);"""),
    (298, """CREATE TABLE look_grants (  -- an archived lanyard (badges.ARCHIVE) the creator lets one person wear: admin look-grant
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      look TEXT NOT NULL,
      PRIMARY KEY (user_id, look)) STRICT;"""),
    # Lookups that walked the whole table on a request or a bot update (tests/test_hot_scan_indexes.py plans each):
    # the per-minute and per-day caps, a Telegram reaction or discussion message, a file's path.
    # comments, contacts, round_apps and gallery_photos also seek the child rows a parent's delete touches.
    # files.owner_id stays unindexed: on an unanalyzed file it would beat files_by_hash in every upload's duplicate check.
    (299, """CREATE INDEX comments_by_user ON comments(user_id, created_at);
    CREATE INDEX comments_by_reply ON comments(reply_to) WHERE reply_to IS NOT NULL;
    CREATE INDEX reports_by_reporter ON reports(reporter_id, created_at);
    CREATE INDEX contacts_by_recipient ON contacts(to_id);
    CREATE INDEX contacts_by_ask ON contacts(ask_id) WHERE ask_id IS NOT NULL;
    CREATE INDEX club_applications_by_user ON club_applications(user_id, created_at);
    CREATE INDEX fchan_posts_by_tg ON fchan_posts(tg_msg);
    CREATE INDEX events_by_chat ON events(chat_id) WHERE chat_id IS NOT NULL;
    CREATE INDEX events_by_channel_msg ON events(channel_msg) WHERE channel_msg IS NOT NULL;
    CREATE INDEX files_by_path ON files(path);
    CREATE INDEX round_apps_by_slot ON round_apps(slot_id) WHERE slot_id IS NOT NULL;
    CREATE INDEX gallery_by_event ON gallery_photos(event_id) WHERE event_id IS NOT NULL;
    CREATE INDEX posts_by_tg_channel ON posts(tg_channel) WHERE tg_channel IS NOT NULL;"""),
    (300, """CREATE TABLE name_share (  -- my answer to "show the creator my name and phone?" (logic/nameshare.py)
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      shared  INTEGER NOT NULL CHECK (shared IN (0, 1)),  -- 0: said no or withdrew (never asked again)
      phone   TEXT CHECK (phone IS NULL OR shared = 1),   -- from Telegram's signed requestContact only
      at      INTEGER NOT NULL) STRICT;"""),
    # Clubs' contact check seeks only President/Vice rows; News groups reactions without a temporary sort.
    (301, """CREATE INDEX members_by_org_role ON org_members(org_id, role, user_id);
    CREATE INDEX reactions_by_kind ON post_reactions(post_id, kind);"""),
    (302, """CREATE TABLE server_errors (
      id INTEGER PRIMARY KEY,
      at INTEGER NOT NULL,
      route TEXT NOT NULL,
      exception TEXT NOT NULL,
      frames TEXT NOT NULL
    ) STRICT;
    CREATE INDEX server_errors_by_at ON server_errors(at);"""),
    # The anonymous New Year pen pal (logic/penpal.py): its consent and queue, pairs with their masks, words, the send
    # caps, never-again pairs and its own bans. A deleted account leaves a pair with a NULL side (the other sees "left").
    (303, """CREATE TABLE penpal_people (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      consent TEXT NOT NULL,
      consent_at INTEGER NOT NULL,
      waiting_since INTEGER,
      joins INTEGER NOT NULL DEFAULT 0,
      reports INTEGER NOT NULL DEFAULT 0) STRICT;
    CREATE INDEX penpal_people_waiting ON penpal_people(waiting_since) WHERE waiting_since IS NOT NULL;
    CREATE TABLE penpal_pairs (
      id INTEGER PRIMARY KEY,
      a INTEGER REFERENCES users(id) ON DELETE SET NULL,
      b INTEGER REFERENCES users(id) ON DELETE SET NULL,
      a_mask INTEGER NOT NULL,
      b_mask INTEGER NOT NULL,
      created_at INTEGER NOT NULL,
      ended_at INTEGER,
      a_out INTEGER,
      b_out INTEGER,
      reported_by TEXT CHECK (reported_by IN ('a', 'b')),
      reported_at INTEGER,
      done_at INTEGER) STRICT;
    CREATE INDEX penpal_pairs_a ON penpal_pairs(a);
    CREATE INDEX penpal_pairs_b ON penpal_pairs(b);
    CREATE INDEX penpal_pairs_reported ON penpal_pairs(done_at) WHERE reported_at IS NOT NULL;
    CREATE TABLE penpal_msgs (
      id INTEGER PRIMARY KEY,
      pair_id INTEGER NOT NULL REFERENCES penpal_pairs(id) ON DELETE CASCADE,
      from_a INTEGER NOT NULL,
      text TEXT NOT NULL,
      created_at INTEGER NOT NULL) STRICT;
    CREATE INDEX penpal_msgs_pair ON penpal_msgs(pair_id, id);
    CREATE TABLE penpal_sends (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL) STRICT;
    CREATE INDEX penpal_sends_by_user ON penpal_sends(user_id, at);
    CREATE TABLE penpal_never (
      a INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      b INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      PRIMARY KEY (a, b),
      CHECK (a < b)) STRICT;
    CREATE INDEX penpal_never_b ON penpal_never(b);
    CREATE TABLE penpal_bans (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL) STRICT;"""),
    # the old door check-ins (an event's guest QR, its team's session) take nothing new (checkin._legacy): the ones left
    # open, never started or never finished, end when last seen (a past end opens no volunteer-shift questions)
    (304, """UPDATE qr_sessions SET ended_at = MIN(CAST(strftime('%s', 'now') AS INTEGER), COALESCE(lease_until, started_at, created_at))
      WHERE ended_at IS NULL AND (event_id IS NOT NULL OR crew_event_id IS NOT NULL);"""),
    # Walk-ins typed by name at the door: no longer stored, and the last ones passed their 30 days.
    (305, """DROP INDEX IF EXISTS door_guests_by_norm;
    DROP INDEX IF EXISTS door_guests_by_event;
    DROP TABLE IF EXISTS door_guests;"""),
    # the Forum's For you counts each post's commenters from the index alone (no sort); every lookup by post still seeks it
    (306, """DROP INDEX fchan_comments_by_post;
    CREATE INDEX fchan_comments_by_post ON fchan_comments(post_id, gone, user_id, at);"""),
    # a forum post's topic: 'advice' (the Forum's Advice), NULL: an ordinary post
    (307, """ALTER TABLE fchan_posts ADD COLUMN topic TEXT;
    CREATE INDEX fchan_posts_topic ON fchan_posts(topic) WHERE topic IS NOT NULL;"""),
    # Research made by students: a proposal keeps its typed questions; approval publishes them as a form its author owns
    # (the author leaves: the survey stays, ownerless); the author sees answers only in sealed batches (research.BATCH)
    (308, """ALTER TABLE research_requests ADD COLUMN spec TEXT;
    ALTER TABLE research_forms ADD COLUMN owner_id INTEGER REFERENCES users(id) ON DELETE SET NULL;
    CREATE INDEX research_forms_by_owner ON research_forms(owner_id);
    ALTER TABLE research_answers ADD COLUMN released INTEGER NOT NULL DEFAULT 0;"""),
    # the Forum's activity notices (fchannel_hot.py): their own switch, on by default
    (309, "ALTER TABLE users ADD COLUMN n_forum_hot INTEGER NOT NULL DEFAULT 1;"),
    # a channel's kk/ru/en announcement came with a wordless picture each (mirror.PIC_GAP): the ones already mirrored as
    # extra posts fold into the post that holds the channel's own translations (wordless posts of one channel within 60 s)
    (310, """CREATE TEMP VIEW bare_posts AS SELECT p.id, p.tg_channel, p.created_at, p.tr_by, p.photo_file_id, p.tg_media FROM posts p
      WHERE p.tg_channel IS NOT NULL AND p.hidden_at IS NULL AND p.body = '' AND p.title = substr((SELECT c.title FROM chats c
        JOIN tg_channels t ON t.id = p.tg_channel WHERE c.org_id = p.org_id AND c.main = 1
        AND rtrim(lower(c.url), '/') = 'https://t.me/' || lower(t.username)), 1, 120);
    CREATE TEMP TABLE fold_bare AS SELECT b.id AS bid, (SELECT t.id FROM bare_posts t WHERE t.tg_channel = b.tg_channel AND t.tr_by = 'tg'
      AND abs(t.created_at - b.created_at) <= 60 ORDER BY t.id LIMIT 1) AS tid FROM bare_posts b WHERE b.tr_by IS NOT 'tg';
    DELETE FROM fold_bare WHERE tid IS NULL;
    UPDATE tg_post_msgs SET post_id = (SELECT tid FROM fold_bare WHERE bid = post_id) WHERE post_id IN (SELECT bid FROM fold_bare);
    UPDATE posts SET
      photo_file_id = COALESCE(photo_file_id, (SELECT b.photo_file_id FROM posts b JOIN fold_bare f ON f.bid = b.id
        WHERE f.tid = posts.id AND b.photo_file_id IS NOT NULL ORDER BY b.id LIMIT 1)),
      tg_media = COALESCE(tg_media, (SELECT b.tg_media FROM posts b JOIN fold_bare f ON f.bid = b.id
        WHERE f.tid = posts.id AND b.tg_media IS NOT NULL ORDER BY b.id LIMIT 1))
      WHERE id IN (SELECT tid FROM fold_bare);
    DELETE FROM posts WHERE id IN (SELECT bid FROM fold_bare);
    DROP TABLE fold_bare;
    DROP VIEW bare_posts;"""),
    # my yes to the assistant's voice input (assistant.VOICE_YES): the recording becomes text on our server, never kept
    (311, """CREATE TABLE kri_voice (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL) STRICT;"""),
    # the official deans' offices poster (Dec 10): every school's dean's office, upserted by code (site, energy, marine existed)
    (312, """INSERT INTO campus_places (kind, code, name_en, name_ru, name_kk, aliases, room, location, school, verified_at, updated_at)
      WITH v(code, name_en, name_ru, name_kk, aliases, room, location, school) AS (VALUES
      ('energy', 'School of Energy and Petroleum Industry', '\u0428\u043a\u043e\u043b\u0430 \u044d\u043d\u0435\u0440\u0433\u0435\u0442\u0438\u043a\u0438 \u0438 \u043d\u0435\u0444\u0442\u0435\u0433\u0430\u0437\u043e\u0432\u043e\u0439 \u0438\u043d\u0434\u0443\u0441\u0442\u0440\u0438\u0438', '\u042d\u043d\u0435\u0440\u0433\u0435\u0442\u0438\u043a\u0430 \u0436\u04d9\u043d\u0435 \u043c\u04b1\u043d\u0430\u0439-\u0433\u0430\u0437 \u0438\u043d\u0434\u0443\u0441\u0442\u0440\u0438\u044f\u0441\u044b \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SEOGI, SEPI, Energy and Petroleum, \u0428\u042d\u0438\u041d\u0413\u0418, \u042d\u041c\u0418\u041c, \u0448\u043a\u043e\u043b\u0430 \u044d\u043d\u0435\u0440\u0433\u0435\u0442\u0438\u043a\u0438 \u0438 \u043d\u0435\u0444\u0442\u0435\u0433\u0430\u0437\u043e\u0432\u043e\u0439 \u0438\u043d\u0434\u0443\u0441\u0442\u0440\u0438\u0438, \u044d\u043d\u0435\u0440\u0433\u0435\u0442\u0438\u043a\u0430 \u0436\u04d9\u043d\u0435 \u043c\u04b1\u043d\u0430\u0439-\u0433\u0430\u0437 \u0438\u043d\u0434\u0443\u0441\u0442\u0440\u0438\u044f\u0441\u044b \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '353', 'dean''s office phone +7 727 357 42 42 (ext. 321); a.ismailov@kbtu.kz, a.kulmukhanbetova@kbtu.kz; Instagram @kbtu_sepi', 'SEOGI'),
      ('geology', 'School of Geology', '\u0428\u043a\u043e\u043b\u0430 \u0433\u0435\u043e\u043b\u043e\u0433\u0438\u0438', '\u0413\u0435\u043e\u043b\u043e\u0433\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SG, Geology, \u0428\u0413, \u0413\u041c, \u0448\u043a\u043e\u043b\u0430 \u0433\u0435\u043e\u043b\u043e\u0433\u0438\u0438, \u0433\u0435\u043e\u043b\u043e\u0433\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '332A/341', 'dean''s office phone +7 727 357 42 42 (ext. 326); a.akhmetzhanov@kbtu.kz, g.ulkhanova@kbtu.kz; Instagram @kbtu_sg', 'GEOLOGY'),
      ('site', 'School of Information Technology and Engineering', '\u0428\u043a\u043e\u043b\u0430 \u0438\u043d\u0444\u043e\u0440\u043c\u0430\u0446\u0438\u043e\u043d\u043d\u044b\u0445 \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439 \u0438 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438', '\u0410\u049b\u043f\u0430\u0440\u0430\u0442\u0442\u044b\u049b \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u0430\u0440 \u0436\u04d9\u043d\u0435 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SITE, IT, IT and Engineering, \u0428\u0418\u0422\u0438\u0418, \u0410\u0422\u0418\u041c, \u0448\u043a\u043e\u043b\u0430 \u0438\u043d\u0444\u043e\u0440\u043c\u0430\u0446\u0438\u043e\u043d\u043d\u044b\u0445 \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439 \u0438 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438, \u0430\u049b\u043f\u0430\u0440\u0430\u0442\u0442\u044b\u049b \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u0430\u0440 \u0436\u04d9\u043d\u0435 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '264', 'first-year support desk; dean''s office phone +7 727 357 42 42 (ext. 346, 348); site_1course@kbtu.kz; Instagram @kbtu.site', 'SITE'),
      ('sam', 'School of Applied Mathematics', '\u0428\u043a\u043e\u043b\u0430 \u043f\u0440\u0438\u043a\u043b\u0430\u0434\u043d\u043e\u0439 \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u043a\u0438', '\u049a\u043e\u043b\u0434\u0430\u043d\u0431\u0430\u043b\u044b \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u043a\u0430 \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SAM, Applied Mathematics, \u0428\u041f\u041c, \u049a\u041c\u041c, \u0448\u043a\u043e\u043b\u0430 \u043f\u0440\u0438\u043a\u043b\u0430\u0434\u043d\u043e\u0439 \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u043a\u0438, \u049b\u043e\u043b\u0434\u0430\u043d\u0431\u0430\u043b\u044b \u043c\u0430\u0442\u0435\u043c\u0430\u0442\u0438\u043a\u0430 \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '317', 'dean''s office phone +7 727 357 42 42 (ext. 318, 319); n.zhylkybaeva@kbtu.kz, l.shylgaubayeva@kbtu.kz; Instagram @kbtu.sam', 'SAM'),
      ('sce', 'School of Chemical Engineering', '\u0428\u043a\u043e\u043b\u0430 \u0445\u0438\u043c\u0438\u0447\u0435\u0441\u043a\u043e\u0439 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438', '\u0425\u0438\u043c\u0438\u044f\u043b\u044b\u049b \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SCE, Chemical Engineering, Bekturov institute, \u0428\u0425\u0418, \u0425\u0418\u041c, \u0448\u043a\u043e\u043b\u0430 \u0445\u0438\u043c\u0438\u0447\u0435\u0441\u043a\u043e\u0439 \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u0438, \u0445\u0438\u043c\u0438\u044f\u043b\u044b\u049b \u0438\u043d\u0436\u0435\u043d\u0435\u0440\u0438\u044f \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '112 (Institute of Chemical Sciences named after Bekturov, off campus)', 'dean''s office phone +7 727 357 42 42 (ext. 496); r.beissenov@kbtu.kz, a.mashrapova@kbtu.kz; Instagram @kbtu_sce', 'SCE'),
      ('business', 'Business School', '\u0411\u0438\u0437\u043d\u0435\u0441 \u0448\u043a\u043e\u043b\u0430', '\u0411\u0438\u0437\u043d\u0435\u0441 \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'BS, Business, \u0411\u0428, \u0411\u041c, \u0431\u0438\u0437\u043d\u0435\u0441 \u0448\u043a\u043e\u043b\u0430, \u0431\u0438\u0437\u043d\u0435\u0441 \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '440/457', 'dean''s office phone +7 727 357 42 42 (ext. 350, 358); e.mukashev@kbtu.kz, a.yerdebayeva@kbtu.kz, a.chalova@kbtu.kz; Instagram @kbtu.bs', 'BS'),
      ('ise', 'International School of Economics', '\u041c\u0435\u0436\u0434\u0443\u043d\u0430\u0440\u043e\u0434\u043d\u0430\u044f \u0448\u043a\u043e\u043b\u0430 \u044d\u043a\u043e\u043d\u043e\u043c\u0438\u043a\u0438', '\u0425\u0430\u043b\u044b\u049b\u0430\u0440\u0430\u043b\u044b\u049b \u044d\u043a\u043e\u043d\u043e\u043c\u0438\u043a\u0430 \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'ISE, Economics, International School of Economics, \u041c\u0428\u042d, \u0425\u042d\u041c, \u043c\u0435\u0436\u0434\u0443\u043d\u0430\u0440\u043e\u0434\u043d\u0430\u044f \u0448\u043a\u043e\u043b\u0430 \u044d\u043a\u043e\u043d\u043e\u043c\u0438\u043a\u0438, \u0445\u0430\u043b\u044b\u049b\u0430\u0440\u0430\u043b\u044b\u049b \u044d\u043a\u043e\u043d\u043e\u043c\u0438\u043a\u0430 \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '400A/403', 'dean''s office phone +7 727 357 42 42 (ext. 355, 383); a.bisembaev@kbtu.kz, s.mereke@kbtu.kz; Instagram @ise.ac', 'ISE'),
      ('smsgt', 'School of Materials Science and Green Technologies', '\u0428\u043a\u043e\u043b\u0430 \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u043e\u0432\u0435\u0434\u0435\u043d\u0438\u044f \u0438 \u0437\u0435\u043b\u0435\u043d\u044b\u0445 \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439', '\u041c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0442\u0430\u043d\u0443 \u0436\u04d9\u043d\u0435 \u0436\u0430\u0441\u044b\u043b \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u0430\u0440 \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SMSGT, Materials Science, Green Technologies, \u0428\u041c\u0438\u0417\u0422, \u041c\u0416\u0422\u041c, \u0448\u043a\u043e\u043b\u0430 \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u043e\u0432\u0435\u0434\u0435\u043d\u0438\u044f \u0438 \u0437\u0435\u043b\u0435\u043d\u044b\u0445 \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u0439, \u043c\u0430\u0442\u0435\u0440\u0438\u0430\u043b\u0442\u0430\u043d\u0443 \u0436\u04d9\u043d\u0435 \u0436\u0430\u0441\u044b\u043b \u0442\u0435\u0445\u043d\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u0430\u0440 \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '102/105/410A', 'dean''s office phone +7 727 357 42 42 (ext. 473, 529); n.beisenkhanov@kbtu.kz, f.kapsalamova@kbtu.kz; Instagram @smsgt_kbtu', 'SMSGT'),
      ('marine', 'Kazakhstan Maritime Academy', '\u041a\u0430\u0437\u0430\u0445\u0441\u0442\u0430\u043d\u0441\u043a\u0430\u044f \u043c\u043e\u0440\u0441\u043a\u0430\u044f \u0430\u043a\u0430\u0434\u0435\u043c\u0438\u044f', '\u049a\u0430\u0437\u0430\u049b\u0441\u0442\u0430\u043d \u0442\u0435\u04a3\u0456\u0437 \u0430\u043a\u0430\u0434\u0435\u043c\u0438\u044f\u0441\u044b', 'KMA, Maritime Academy, \u041a\u041c\u0410, \u049a\u0422\u0410, \u043a\u0430\u0437\u0430\u0445\u0441\u0442\u0430\u043d\u0441\u043a\u0430\u044f \u043c\u043e\u0440\u0441\u043a\u0430\u044f \u0430\u043a\u0430\u0434\u0435\u043c\u0438\u044f, \u049b\u0430\u0437\u0430\u049b\u0441\u0442\u0430\u043d \u0442\u0435\u04a3\u0456\u0437 \u0430\u043a\u0430\u0434\u0435\u043c\u0438\u044f\u0441\u044b, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '255', 'dean''s office phone +7 727 357 42 42 (ext. 390, 395); r.biktashev@kbtu.kz, g.nurlaeva@kbtu.kz; Instagram @kma.kbtu', 'KMA'),
      ('sss', 'School of Social Sciences', '\u0428\u043a\u043e\u043b\u0430 \u0441\u043e\u0446\u0438\u0430\u043b\u044c\u043d\u044b\u0445 \u043d\u0430\u0443\u043a', '\u04d8\u043b\u0435\u0443\u043c\u0435\u0442\u0442\u0456\u043a \u0493\u044b\u043b\u044b\u043c\u0434\u0430\u0440 \u043c\u0435\u043a\u0442\u0435\u0431\u0456', 'SSS, Social Sciences, \u0428\u0421\u041d, \u04d8\u0492\u041c, \u0448\u043a\u043e\u043b\u0430 \u0441\u043e\u0446\u0438\u0430\u043b\u044c\u043d\u044b\u0445 \u043d\u0430\u0443\u043a, \u04d9\u043b\u0435\u0443\u043c\u0435\u0442\u0442\u0456\u043a \u0493\u044b\u043b\u044b\u043c\u0434\u0430\u0440 \u043c\u0435\u043a\u0442\u0435\u0431\u0456, \u0434\u0435\u043a\u0430\u043d\u0430\u0442, \u0434\u0435\u043a\u0430\u043d, dean', '332/333', 'dean''s office phone +7 727 357 42 42 (ext. 400, 405); m.kusaiyn@kbtu.kz, a.kalmurza@kbtu.kz', 'SSS')
      ) SELECT 'dean', v.*, strftime('%s', 'now'), strftime('%s', 'now') FROM v WHERE true
      ON CONFLICT(code) DO UPDATE SET name_ru = excluded.name_ru, name_kk = excluded.name_kk,
        aliases = excluded.aliases, room = excluded.room, location = excluded.location, school = excluded.school,
        verified_at = excluded.verified_at, updated_at = excluded.updated_at;"""),
    # my choice for a thumbs down in the assistant (assistant.DISLIKE_YES): send=1 keeps its question and answer, 0 only counts
    (313, """CREATE TABLE kri_dislike (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      send INTEGER NOT NULL CHECK (send IN (0, 1)),
      at INTEGER NOT NULL) STRICT;"""),
    # Organisations' lists, "is this you?" (logic/claims.py), in place of profile_suggestions. Its rows were kept under
    # the policy's "up to 30 days" and are dropped, never moved into rows that wait for good.
    (314, """CREATE TABLE import_batches (  -- a list loaded; holds no row's data
      id INTEGER PRIMARY KEY,
      org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      admin_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
      sheet TEXT NOT NULL,
      sha256 BLOB NOT NULL UNIQUE,                    -- the same file twice is refused
      n_rows INTEGER NOT NULL,
      created_at INTEGER NOT NULL) STRICT;
    CREATE INDEX import_batches_by_org ON import_batches(org_id, created_at);
    CREATE INDEX import_batches_by_admin ON import_batches(admin_id);
    CREATE TABLE pending_claims (  -- a list's row, waiting (with no end date) for its person's answer
      id INTEGER PRIMARY KEY,
      batch_id INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
      user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- whose it is, once matched
      tg_id INTEGER,
      username TEXT,                                  -- lowercase, no @
      phone TEXT,                                     -- +7XXXXXXXXXX
      student_id TEXT,
      first_name TEXT,                                -- the names check a match, never make one
      last_name TEXT,
      fields TEXT NOT NULL DEFAULT '{}',              -- JSON the card offers: phone, school, course
      status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),  -- answered: all of the above but user_id is cleared
      created_at INTEGER NOT NULL,
      answered_at INTEGER,
      CHECK (status != 'pending' OR tg_id IS NOT NULL OR username IS NOT NULL OR phone IS NOT NULL OR student_id IS NOT NULL)) STRICT;
    CREATE INDEX pending_claims_by_batch ON pending_claims(batch_id);
    CREATE INDEX pending_claims_by_user ON pending_claims(user_id);
    CREATE INDEX pending_claims_by_tg ON pending_claims(tg_id);
    CREATE INDEX pending_claims_by_username ON pending_claims(username);
    CREATE INDEX pending_claims_by_phone ON pending_claims(phone);
    CREATE INDEX pending_claims_by_sid ON pending_claims(student_id);
    ALTER TABLE suggestion_consents ADD COLUMN batch_id INTEGER REFERENCES import_batches(id) ON DELETE SET NULL;
    CREATE INDEX suggestion_consents_by_batch ON suggestion_consents(batch_id);
    DROP TABLE profile_suggestions;"""),
    # "Sunday at KBTU" (logic/sunday.py): the last yes to the location check and that day's tries; never a coordinate
    (315, """CREATE TABLE sunday_tries (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      consent TEXT NOT NULL,
      consent_at INTEGER NOT NULL,
      day INTEGER NOT NULL,
      tries INTEGER NOT NULL) STRICT;"""),
    # Wrong codes typed at a bot sign-in: an attempt dies after web_auth.BOT_TRIES.
    (316, "ALTER TABLE web_bot_logins ADD COLUMN tries INTEGER NOT NULL DEFAULT 0;"),
    # Dec 11: Student services is now the Department of Youth Policy, in 729; 155 is the psychologist's office
    (317, """UPDATE campus_places SET name_en = 'Department of Youth Policy (DMP)', name_ru = '\u0414\u0435\u043f\u0430\u0440\u0442\u0430\u043c\u0435\u043d\u0442 \u043c\u043e\u043b\u043e\u0434\u0435\u0436\u043d\u043e\u0439 \u043f\u043e\u043b\u0438\u0442\u0438\u043a\u0438 (DMP)',
        name_kk = '\u0416\u0430\u0441\u0442\u0430\u0440 \u0441\u0430\u044f\u0441\u0430\u0442\u044b \u0434\u0435\u043f\u0430\u0440\u0442\u0430\u043c\u0435\u043d\u0442\u0456', aliases = 'DMP, Student services, Student Affairs, \u0414\u041c\u041f, \u0440\u0430\u0431\u043e\u0442\u0430 \u0441\u043e \u0441\u0442\u0443\u0434\u0435\u043d\u0442\u0430\u043c\u0438, \u0441\u0442\u0443\u0434\u0435\u043d\u0442\u0442\u0435\u0440\u043c\u0435\u043d \u0436\u04b1\u043c\u044b\u0441',
        room = '729', location = NULL, verified_at = strftime('%s', 'now'), updated_at = strftime('%s', 'now') WHERE code = 'students';
    INSERT INTO campus_places (kind, code, name_en, name_ru, name_kk, aliases, room, verified_at, updated_at)
      VALUES ('place', 'psychologist', 'Psychologist''s office', '\u041a\u0430\u0431\u0438\u043d\u0435\u0442 \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0430', '\u041f\u0441\u0438\u0445\u043e\u043b\u043e\u0433 \u043a\u0430\u0431\u0438\u043d\u0435\u0442\u0456',
        'psychological service, \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u0447\u0435\u0441\u043a\u0430\u044f \u0441\u043b\u0443\u0436\u0431\u0430, \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u044b\u049b \u049b\u044b\u0437\u043c\u0435\u0442', '155', strftime('%s', 'now'), strftime('%s', 'now'))
      ON CONFLICT(code) DO UPDATE SET room = excluded.room, updated_at = excluded.updated_at;"""),
    # Announcements found in group chats (logic/groupfind.py): the groups and the admin's switch; the candidates
    (318, """CREATE TABLE group_reads (
      chat_id INTEGER PRIMARY KEY,
      title TEXT NOT NULL,
      name TEXT NOT NULL DEFAULT '',                  -- its public @name
      bot INTEGER NOT NULL DEFAULT 0,                 -- our bot is in it (else only the userbot)
      mode INTEGER CHECK (mode IN (0, 1))             -- the admin's word; NULL: groupfind.reads decides
    ) STRICT;
    CREATE TABLE group_found (
      id INTEGER PRIMARY KEY,
      title TEXT NOT NULL,
      place TEXT NOT NULL,
      starts_at INTEGER NOT NULL,
      form TEXT NOT NULL,                             -- the model's form, JSON
      link TEXT,
      event_id INTEGER REFERENCES events(id) ON DELETE SET NULL,
      done_at INTEGER,                                -- an org's draft now, or dismissed
      at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX group_found_starts ON group_found(starts_at);
    CREATE INDEX group_found_event ON group_found(event_id);"""),
    # "The creator may see my name and phone" is gone (owner, Dec 11): the answers, the phones and their log rows with it
    (319, """DROP TABLE name_share;
    DELETE FROM audit_log WHERE action = 'name_share';"""),
    # SITE's Senate was there twice (owner, Dec 11): club 45 goes into the school's own org 5 and is hidden, its own member
    # rows kept (the way back: the org_merge line). Anywhere else the two don't match and nothing happens.
    (320, """CREATE TEMP TABLE mrg AS SELECT a.id AS src, b.id AS dst FROM orgs a, orgs b
      WHERE a.id = 45 AND a.slug = 'sitesenate' AND a.status = 'active' AND b.id = 5 AND b.slug = 'site' AND b.status = 'active';
    CREATE TEMP TABLE mrg_in AS SELECT m.user_id, CASE WHEN m.role = 'president' AND EXISTS (SELECT 1 FROM org_members
        WHERE org_id = dst AND role = 'president') THEN 'vice' ELSE m.role END AS role FROM mrg JOIN org_members m ON m.org_id = src
      WHERE m.user_id NOT IN (SELECT user_id FROM org_members WHERE org_id = dst)
        AND m.user_id NOT IN (SELECT user_id FROM org_bans WHERE org_id = dst);
    INSERT INTO audit_log (action, target, data, at) SELECT 'org_merge', 'org:' || src, json_object('into', dst,
        'posts', (SELECT json_group_array(id) FROM posts WHERE org_id = src), 'chats', (SELECT json_group_array(id) FROM chats WHERE org_id = src),
        'main', (SELECT id FROM chats WHERE org_id = src AND main = 1),
        'short_links', (SELECT json_group_array(slug) FROM short_links WHERE org_id = src),
        'subscribers', (SELECT json_group_array(user_id) FROM subscriptions WHERE org_id = src
          AND user_id NOT IN (SELECT user_id FROM subscriptions WHERE org_id = dst)),
        'links_before', (SELECT links FROM orgs WHERE id = dst)), unixepoch() FROM mrg;
    INSERT INTO org_members (org_id, user_id, role, joined_at, role_id) SELECT dst, user_id, x.role, unixepoch(),
      (SELECT id FROM org_roles WHERE org_id = dst AND fixed = 1 AND level = x.role) FROM mrg, mrg_in x;
    INSERT INTO audit_log (action, target, data, at) SELECT 'role_change', 'user:' || user_id,
      json_object('org', dst, 'role', role, 'by', 'merge of org ' || src), unixepoch() FROM mrg, mrg_in;
    INSERT OR IGNORE INTO subscriptions (user_id, org_id, created_at) SELECT user_id, dst, s.created_at FROM mrg JOIN subscriptions s ON s.org_id = src;
    UPDATE posts SET org_id = dst FROM mrg WHERE org_id = src;
    UPDATE auto_events SET org_id = dst FROM mrg WHERE org_id = src;
    UPDATE short_links SET org_id = dst FROM mrg WHERE org_id = src;
    -- a group's sync and its place (the old club's departments) don't come along: the school's leaders link it anew
    INSERT INTO audit_log (action, target, data, at) SELECT 'chat_sync_unlink', 'chat:' || chat_id,
      json_object('org', org_id, 'kind', kind, 'tag', tag_id), unixepoch() FROM mrg JOIN chat_sync ON org_id = src;
    DELETE FROM chat_sync WHERE org_id IN (SELECT src FROM mrg);
    DELETE FROM chat_place WHERE org_id IN (SELECT src FROM mrg);
    UPDATE chats SET org_id = dst, main = main AND NOT EXISTS (SELECT 1 FROM chats c WHERE c.org_id = dst AND c.main = 1) FROM mrg WHERE org_id = src;
    UPDATE orgs SET links = (SELECT json_group_array(value) FROM (SELECT j.value, MIN(o.id = src) AS late, MIN(j.key) AS nth
        FROM orgs o, json_each(CASE WHEN json_valid(o.links) THEN o.links ELSE '[]' END) j WHERE o.id IN (src, dst)
        GROUP BY j.value ORDER BY late, nth LIMIT 6)) FROM mrg WHERE orgs.id = dst;
    UPDATE orgs SET status = 'hidden' FROM mrg WHERE orgs.id = src;
    INSERT INTO audit_log (action, target, data, at) SELECT 'org_hide', 'org:' || src, json_object('hidden', json('true'), 'by', 'merge into org ' || dst), unixepoch() FROM mrg;
    DROP TABLE mrg_in;
    DROP TABLE mrg;"""),
    # Dec 12: 149 is chief psychologist Melita; 155 is the other psychologists. DMP stays in 729.
    (321, """UPDATE campus_places SET name_en = 'Psychological service: other psychologists',
        name_ru = '\u041f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u0447\u0435\u0441\u043a\u0430\u044f \u0441\u043b\u0443\u0436\u0431\u0430: \u043e\u0441\u0442\u0430\u043b\u044c\u043d\u044b\u0435 \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438', name_kk = '\u041f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u044b\u049b \u049b\u044b\u0437\u043c\u0435\u0442: \u0431\u0430\u0441\u049b\u0430 \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0442\u0430\u0440',
        room = '155', location = NULL, verified_at = unixepoch(), updated_at = unixepoch() WHERE code = 'psychologist';
    INSERT INTO campus_places (kind, code, name_en, name_ru, name_kk, aliases, room, verified_at, updated_at)
      VALUES ('place', 'chief_psychologist', 'Chief psychologist Melita', '\u0413\u043b\u0430\u0432\u043d\u044b\u0439 \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433 \u041c\u0435\u043b\u0438\u0442\u0430', '\u0411\u0430\u0441 \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433 \u041c\u0435\u043b\u0438\u0442\u0430',
        'psychological service, \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u0447\u0435\u0441\u043a\u0430\u044f \u0441\u043b\u0443\u0436\u0431\u0430, \u043f\u0441\u0438\u0445\u043e\u043b\u043e\u0433\u0438\u044f\u043b\u044b\u049b \u049b\u044b\u0437\u043c\u0435\u0442', '149', unixepoch(), unixepoch())
      ON CONFLICT(code) DO UPDATE SET name_en = excluded.name_en, name_ru = excluded.name_ru, name_kk = excluded.name_kk,
        room = excluded.room, location = NULL, verified_at = excluded.verified_at, updated_at = excluded.updated_at;"""),
    # Code attempts cannot cross into the explicit Telegram approval flow.
    (322, """DELETE FROM web_bot_logins;
    ALTER TABLE web_bot_logins DROP COLUMN tries;
    ALTER TABLE web_bot_logins ADD COLUMN device TEXT NOT NULL DEFAULT '';
    ALTER TABLE web_bot_logins ADD COLUMN approval BLOB;
    ALTER TABLE web_bot_logins ADD COLUMN confirmed INTEGER NOT NULL DEFAULT 0 CHECK (confirmed IN (0, 1));
    CREATE UNIQUE INDEX web_bot_logins_approval ON web_bot_logins(approval);"""),
    # Invalidate old approvals. A delivered session keeps its private revocation button until it ends.
    (323, """DELETE FROM web_bot_logins;
    DROP INDEX web_bot_logins_approval;
    ALTER TABLE web_bot_logins DROP COLUMN approval;
    ALTER TABLE web_bot_logins DROP COLUMN confirmed;
    ALTER TABLE web_bot_logins DROP COLUMN profile;
    ALTER TABLE web_bot_logins ADD COLUMN session BLOB REFERENCES web_sessions(digest) ON DELETE SET NULL;
    ALTER TABLE web_bot_logins ADD COLUMN revocation BLOB;
    ALTER TABLE web_bot_logins ADD COLUMN notified INTEGER NOT NULL DEFAULT 0 CHECK (notified IN (0, 1));
    CREATE UNIQUE INDEX web_bot_logins_revocation ON web_bot_logins(revocation);
    CREATE INDEX web_bot_logins_session ON web_bot_logins(session);"""),
    # Recover a lost collection response without minting another session.
    (324, "ALTER TABLE web_bot_logins ADD COLUMN collected_at INTEGER;"),
    (325, """CREATE TABLE chess_tournaments (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
      code TEXT NOT NULL UNIQUE,
      name TEXT NOT NULL,
      format TEXT NOT NULL CHECK (format IN ('round_robin', 'knockout')),
      capacity INTEGER NOT NULL CHECK (capacity BETWEEN 2 AND 32),
      control TEXT NOT NULL,
      legs INTEGER NOT NULL CHECK (legs IN (1, 2)),
      state TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'running', 'finished', 'cancelled')),
      created_at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX chess_tournaments_creator ON chess_tournaments(created_by);
    CREATE TABLE chess_tournament_entries (
      tournament_id INTEGER NOT NULL REFERENCES chess_tournaments(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      status TEXT NOT NULL CHECK (status IN ('invited', 'pending', 'confirmed', 'declined')),
      consent_at INTEGER,
      PRIMARY KEY (tournament_id, user_id)
    ) STRICT;
    CREATE INDEX chess_tournament_entries_user ON chess_tournament_entries(user_id);
    CREATE TABLE chess_tournament_ties (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      tournament_id INTEGER NOT NULL REFERENCES chess_tournaments(id) ON DELETE CASCADE,
      target INTEGER NOT NULL,
      previous INTEGER NOT NULL,
      control TEXT NOT NULL,
      legs INTEGER NOT NULL CHECK (legs IN (1, 2)),
      UNIQUE (tournament_id, target, previous)
    ) STRICT;
    CREATE TABLE chess_tournament_matches (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      tournament_id INTEGER NOT NULL REFERENCES chess_tournaments(id) ON DELETE CASCADE,
      tie_id INTEGER REFERENCES chess_tournament_ties(id) ON DELETE CASCADE,
      round INTEGER NOT NULL,
      slot INTEGER NOT NULL,
      a INTEGER REFERENCES users(id) ON DELETE SET NULL,
      b INTEGER REFERENCES users(id) ON DELETE SET NULL,
      winner INTEGER REFERENCES users(id) ON DELETE SET NULL,
      done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
      UNIQUE (tournament_id, tie_id, round, slot)
    ) STRICT;
    CREATE INDEX chess_tournament_matches_main ON chess_tournament_matches(tournament_id, round, slot) WHERE tie_id IS NULL;
    CREATE TABLE chess_tournament_games (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      match_id INTEGER NOT NULL REFERENCES chess_tournament_matches(id) ON DELETE CASCADE,
      leg INTEGER NOT NULL CHECK (leg IN (1, 2)),
      game_id INTEGER UNIQUE REFERENCES chess_games(id) ON DELETE SET NULL,
      a_ready INTEGER,
      b_ready INTEGER,
      result TEXT CHECK (result IN ('w', 'b', 'draw', 'void')),
      white_accuracy REAL CHECK (white_accuracy BETWEEN 0 AND 100),
      black_accuracy REAL CHECK (black_accuracy BETWEEN 0 AND 100),
      UNIQUE (match_id, leg)
    ) STRICT;"""),
    # Watching a tournament board requires both players to opt in when ready.
    (326, """ALTER TABLE chess_tournament_games ADD COLUMN a_watch INTEGER NOT NULL DEFAULT 0 CHECK (a_watch IN (0, 1));
    ALTER TABLE chess_tournament_games ADD COLUMN b_watch INTEGER NOT NULL DEFAULT 0 CHECK (b_watch IN (0, 1));"""),
    # Preserve the existing parent tables and rebuild only the fixture slots, which have no referencing tables.
    (327, """ALTER TABLE chess_tournaments ADD COLUMN knockout_legs INTEGER CHECK (knockout_legs IS NULL OR (knockout_legs BETWEEN 3 AND 10 AND format = 'knockout'));
    ALTER TABLE chess_tournaments ADD COLUMN finished_at INTEGER;
    UPDATE chess_tournaments SET finished_at = unixepoch() WHERE state IN ('finished', 'cancelled');
    ALTER TABLE chess_tournament_games RENAME TO chess_tournament_games_old;
    CREATE TABLE chess_tournament_games (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      match_id INTEGER NOT NULL REFERENCES chess_tournament_matches(id) ON DELETE CASCADE,
      leg INTEGER NOT NULL CHECK (leg BETWEEN 1 AND 10),
      game_id INTEGER UNIQUE REFERENCES chess_games(id) ON DELETE SET NULL,
      a_ready INTEGER,
      b_ready INTEGER,
      result TEXT CHECK (result IN ('w', 'b', 'draw', 'void')),
      white_accuracy REAL CHECK (white_accuracy BETWEEN 0 AND 100),
      black_accuracy REAL CHECK (black_accuracy BETWEEN 0 AND 100),
      a_watch INTEGER NOT NULL DEFAULT 0 CHECK (a_watch IN (0, 1)),
      b_watch INTEGER NOT NULL DEFAULT 0 CHECK (b_watch IN (0, 1)),
      UNIQUE (match_id, leg)
    ) STRICT;
    INSERT INTO chess_tournament_games
      SELECT id, match_id, leg, game_id, a_ready, b_ready, result, white_accuracy, black_accuracy, a_watch, b_watch
      FROM chess_tournament_games_old;
    DELETE FROM sqlite_sequence WHERE name = 'chess_tournament_games';
    UPDATE sqlite_sequence SET name = 'chess_tournament_games' WHERE name = 'chess_tournament_games_old';
    DROP TABLE chess_tournament_games_old;"""),
    # Expire tournament data and remove legacy invitations and unverified accuracy.
    (328, """ALTER TABLE chess_tournaments ADD COLUMN expires_at INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE chess_games ADD COLUMN tournament_id INTEGER REFERENCES chess_tournaments(id) ON DELETE CASCADE;
    UPDATE chess_games SET tournament_id = (SELECT m.tournament_id FROM chess_tournament_games g
        JOIN chess_tournament_matches m ON m.id = g.match_id WHERE g.game_id = chess_games.id)
        WHERE id IN (SELECT game_id FROM chess_tournament_games WHERE game_id IS NOT NULL);
    CREATE INDEX chess_games_tournament ON chess_games(tournament_id) WHERE tournament_id IS NOT NULL;
    UPDATE chess_tournaments SET expires_at = CASE WHEN finished_at IS NOT NULL THEN finished_at + 2592000
        ELSE MIN(created_at + 7776000, MAX(created_at, COALESCE((SELECT MAX(COALESCE(g.ended_at, g.started_at / 1000))
            FROM chess_games g WHERE g.tournament_id = chess_tournaments.id), created_at)) + 2592000) END;
    CREATE INDEX chess_tournaments_expires ON chess_tournaments(expires_at);
    DELETE FROM chess_tournament_entries WHERE status = 'invited' OR consent_at IS NULL;
    ALTER TABLE chess_tournament_games DROP COLUMN white_accuracy;
    ALTER TABLE chess_tournament_games DROP COLUMN black_accuracy;
    ALTER TABLE chess_players ADD COLUMN game_alerts INTEGER NOT NULL DEFAULT 0 CHECK (game_alerts IN (0, 1));
    DELETE FROM bot_outbox WHERE kind IN ('chess_started', 'chess_finished');"""),
    # Forum comments live in the app: a Telegram comment's words and its author's Telegram display name from now on (older
    # rows stay NULL: not imported); an app comment may be anonymous, under a nick of its own (the account stays on the row
    # for caps, deletion and account erasure, as an anonymous post's does; never in an answer).
    (329, """ALTER TABLE fchan_comments ADD COLUMN body TEXT;
    ALTER TABLE fchan_comments ADD COLUMN name TEXT;
    ALTER TABLE fchan_signed ADD COLUMN anon INTEGER NOT NULL DEFAULT 0 CHECK (anon IN (0, 1));
    ALTER TABLE fchan_signed ADD COLUMN nick_a INTEGER;
    ALTER TABLE fchan_signed ADD COLUMN nick_n INTEGER;"""),
    # One seasonal application per student; the index arbitrates simultaneous nickname claims.
    (330, """CREATE TABLE mc_applications (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
        nickname TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(nickname) BETWEEN 3 AND 16),
        discord TEXT NOT NULL CHECK (length(discord) BETWEEN 1 AND 80),
        join_code TEXT NOT NULL UNIQUE,
        consent TEXT NOT NULL,
        consent_at INTEGER NOT NULL,
        created_at INTEGER NOT NULL,
        updated_at INTEGER NOT NULL
    );"""),
    # The organizer's game server pulls its whitelist with one revocable token per org; only its digest is kept.
    (331, """CREATE TABLE mc_sync_tokens (
        org_id INTEGER PRIMARY KEY REFERENCES orgs(id) ON DELETE CASCADE,
        digest BLOB NOT NULL UNIQUE,
        created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at INTEGER NOT NULL,
        fetched_at INTEGER
    );"""),
    # Sign-in notices have no callback; preserve pending logins and their browser sessions.
    (332, """DROP INDEX web_bot_logins_revocation;
    ALTER TABLE web_bot_logins DROP COLUMN revocation;"""),
    # Private answers never enter public reply, moderation, feed-face or Telegram queries.
    (333, """ALTER TABLE fchan_posts ADD COLUMN sensitive INTEGER NOT NULL DEFAULT 0 CHECK (sensitive IN (0, 1));
    ALTER TABLE fchan_posts ADD COLUMN answer_guarantee INTEGER NOT NULL DEFAULT 0 CHECK (answer_guarantee IN (0, 1));
    CREATE INDEX fchan_posts_guarantee ON fchan_posts(posted_at) WHERE answer_guarantee = 1 AND status = 'live';
    CREATE TABLE fchan_private (
        id INTEGER PRIMARY KEY,
        post_id INTEGER NOT NULL REFERENCES fchan_posts(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        body TEXT NOT NULL,
        anon INTEGER NOT NULL CHECK (anon IN (0, 1)),
        nick_a INTEGER,
        nick_n INTEGER,
        created_at INTEGER NOT NULL,
        consent TEXT NOT NULL,
        deleted INTEGER NOT NULL DEFAULT 0 CHECK (deleted IN (0, 1))
    ) STRICT;
    CREATE INDEX fchan_private_post ON fchan_private(post_id, created_at);
    CREATE INDEX fchan_private_user ON fchan_private(user_id, created_at);
    CREATE TABLE fchan_guarantee (
        post_id INTEGER PRIMARY KEY REFERENCES fchan_posts(id) ON DELETE CASCADE,
        started_at INTEGER NOT NULL,
        finished_at INTEGER,
        body TEXT
    ) STRICT;"""),
    # The comment a Telegram comment answers (its message in the group): the app's thread quotes it.
    (334, "ALTER TABLE fchan_comments ADD COLUMN reply_to INTEGER;"),
    # Lookups by kind (sweeps, cancels, account deletion), the 30-day tgc sweep and an account's deletion read an index,
    # not the whole table, while they hold the write lock.
    (335, """CREATE INDEX outbox_kind ON bot_outbox(kind, ref);
    CREATE INDEX tgc_comments_by_created ON tgc_comments(created_at);
    CREATE INDEX post_reads_by_user ON post_reads(user_id);
    CREATE INDEX regs_by_checker ON registrations(checked_in_by) WHERE checked_in_by IS NOT NULL;"""),
    # A forum post's topic (ai.POST_TAGS), named by the moderation call itself: the feed's filter.
    (336, "ALTER TABLE fchan_posts ADD COLUMN tag TEXT;"),
    # "Show me as a mutual friend" (logic/pymk.py NAME_CONSENT): a row is my yes to that text, off by default.
    (337, """CREATE TABLE mutual_names (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        version TEXT NOT NULL,
        at INTEGER NOT NULL) STRICT;"""),
    # Scale (10k students, 200k forum rows): the 5-minute hot round reads only posts with a comment in the hour, its
    # reactions pass only the week's live posts, and the nightly words wipe only comments that still have words.
    (338, """CREATE INDEX fchan_comments_by_at ON fchan_comments(at, post_id);
    CREATE INDEX fchan_replies_by_created ON fchan_replies(created_at, post_id);
    CREATE INDEX fchan_comments_words ON fchan_comments(at) WHERE body IS NOT NULL;
    CREATE INDEX fchan_posts_live_posted ON fchan_posts(posted_at) WHERE status = 'live' AND tg_msg > 0;"""),
    # Career recommendations are gone and the policy no longer names them (2026-12-22): their stored yeses and chosen
    # programmes go; the tables stay (account deletion still lists career_people).
    (339, """DELETE FROM career_tracks;
    DELETE FROM career_people;"""),
    # What open phones hear about (kbtu/live.py): one row per change anyone may see, a topic and an id, never who or when.
    # Triggers, not calls: the app, the bot and the admin commands all write these tables. What only its author sees
    # (a post or a reply still held, a hidden post deleted or swept) writes no row: a gap in the numbers would tell that
    # someone is writing, a hidden post's sweep (30 days to the minute) when it was written.
    # The log keeps its newest ~2000 rows by itself; the newest row always stays, so the numbers never go back.
    (340, """CREATE TABLE live_log (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        topic TEXT NOT NULL,
        ref INTEGER NOT NULL) STRICT;
    CREATE TRIGGER live_log_trim AFTER INSERT ON live_log WHEN NEW.seq % 256 = 0 BEGIN
      DELETE FROM live_log WHERE seq <= NEW.seq - 2000;
    END;
    CREATE TRIGGER live_fchan_posts AFTER UPDATE ON fchan_posts
      WHEN (OLD.status = 'live' AND COALESCE(OLD.tg_msg, 0) > 0 OR NEW.status = 'live' AND COALESCE(NEW.tg_msg, 0) > 0)
        AND (NEW.body IS NOT OLD.body OR NEW.comments IS NOT OLD.comments OR NEW.edited_at IS NOT OLD.edited_at OR NEW.reactions IS NOT OLD.reactions OR NEW.rules_msg IS NOT OLD.rules_msg OR NEW.help_until IS NOT OLD.help_until OR NEW.sign IS NOT OLD.sign OR NEW.tag IS NOT OLD.tag OR NEW.status IS NOT OLD.status OR NEW.tg_msg IS NOT OLD.tg_msg) BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.id);
    END;
    CREATE TRIGGER live_fchan_posts_new AFTER INSERT ON fchan_posts
      WHEN NEW.status = 'live' AND COALESCE(NEW.tg_msg, 0) > 0 BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.id);
    END;
    CREATE TRIGGER live_fchan_posts_gone AFTER DELETE ON fchan_posts
      WHEN OLD.status = 'live' AND COALESCE(OLD.tg_msg, 0) > 0 BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', OLD.id);
    END;
    CREATE TRIGGER live_fchan_hearts_new AFTER INSERT ON fchan_hearts BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_hearts_gone AFTER DELETE ON fchan_hearts
      WHEN EXISTS (SELECT 1 FROM fchan_posts WHERE id = OLD.post_id AND status = 'live' AND tg_msg > 0) BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', OLD.post_id);
    END;
    CREATE TRIGGER live_fchan_coming_new AFTER INSERT ON fchan_coming BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_coming_gone AFTER DELETE ON fchan_coming
      WHEN EXISTS (SELECT 1 FROM fchan_posts WHERE id = OLD.post_id AND status = 'live' AND tg_msg > 0) BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', OLD.post_id);
    END;
    CREATE TRIGGER live_fchan_hearts AFTER UPDATE OF emoji ON fchan_hearts
      WHEN NEW.emoji != OLD.emoji BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_voted AFTER INSERT ON fchan_voted BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_polls AFTER UPDATE OF closes_at ON fchan_polls
      WHEN NEW.closes_at IS NOT NULL AND NEW.closes_at IS NOT OLD.closes_at BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fp', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_comments_new AFTER INSERT ON fchan_comments BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fc', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_comments AFTER UPDATE OF gone, body ON fchan_comments
      WHEN NEW.gone != OLD.gone OR NEW.body IS NOT OLD.body AND NEW.body IS NOT NULL BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fc', NEW.post_id);
    END;
    CREATE TRIGGER live_fchan_replies AFTER UPDATE OF status, tg_msg, body ON fchan_replies
      WHEN (OLD.status = 'live' AND COALESCE(OLD.tg_msg, 0) > 0) != (NEW.status = 'live' AND COALESCE(NEW.tg_msg, 0) > 0)
        OR NEW.status = 'live' AND COALESCE(NEW.tg_msg, 0) > 0 AND NEW.body != OLD.body BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fc', NEW.post_id);
    END;
    CREATE TRIGGER live_events AFTER UPDATE ON events
      WHEN (NEW.status != 'draft' OR OLD.status != 'draft')
        AND (NEW.status IS NOT OLD.status OR NEW.title IS NOT OLD.title OR NEW.description IS NOT OLD.description OR NEW.starts_at IS NOT OLD.starts_at OR NEW.ends_at IS NOT OLD.ends_at OR NEW.place IS NOT OLD.place OR NEW.online IS NOT OLD.online OR NEW.cover_file_id IS NOT OLD.cover_file_id OR NEW.seats IS NOT OLD.seats OR NEW.price IS NOT OLD.price OR NEW.reg_until IS NOT OLD.reg_until OR NEW.visibility IS NOT OLD.visibility OR NEW.hidden_at IS NOT OLD.hidden_at OR NEW.ended_at IS NOT OLD.ended_at) BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('ev', 0);
    END;
    CREATE TRIGGER live_events_new AFTER INSERT ON events WHEN NEW.status != 'draft' BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('ev', 0);
    END;
    CREATE TRIGGER live_events_gone AFTER DELETE ON events WHEN OLD.status != 'draft' BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('ev', 0);
    END;
    CREATE TRIGGER live_fchan_replies_gone AFTER DELETE ON fchan_replies
      WHEN OLD.status = 'live' AND OLD.tg_msg > 0 AND EXISTS (SELECT 1 FROM fchan_posts WHERE id = OLD.post_id AND status = 'live' AND tg_msg > 0) BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fc', OLD.post_id);
    END;
    CREATE TRIGGER live_posts_new AFTER INSERT ON posts BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('po', 0);
    END;
    CREATE TRIGGER live_posts AFTER UPDATE ON posts
      WHEN NEW.title IS NOT OLD.title OR NEW.body IS NOT OLD.body OR NEW.photo_file_id IS NOT OLD.photo_file_id OR NEW.pinned IS NOT OLD.pinned OR NEW.featured_until IS NOT OLD.featured_until OR NEW.hidden_at IS NOT OLD.hidden_at OR NEW.casting_cancelled_at IS NOT OLD.casting_cancelled_at BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('po', 0);
    END;
    CREATE TRIGGER live_posts_gone AFTER DELETE ON posts BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('po', 0);
    END;
    CREATE TRIGGER live_comments_new AFTER INSERT ON comments BEGIN
      INSERT INTO live_log (topic, ref) VALUES (CASE WHEN NEW.event_id IS NULL THEN 'cp' ELSE 'ce' END, COALESCE(NEW.event_id, NEW.post_id));
    END;
    CREATE TRIGGER live_comments AFTER UPDATE OF deleted_at ON comments BEGIN
      INSERT INTO live_log (topic, ref) VALUES (CASE WHEN NEW.event_id IS NULL THEN 'cp' ELSE 'ce' END, COALESCE(NEW.event_id, NEW.post_id));
    END;
    """),

    (341, """ALTER TABLE fchan_replies ADD COLUMN published_at INTEGER;
    INSERT INTO meta (key, value) VALUES ('fch_photo_history', unixepoch());
    ALTER TABLE fchan_comments ADD COLUMN photo_file TEXT;
    ALTER TABLE fchan_comments ADD COLUMN photo_source TEXT;
    ALTER TABLE fchan_comments ADD COLUMN photo_hidden INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE fchan_comments ADD COLUMN photo_retry INTEGER NOT NULL DEFAULT 0;
    CREATE INDEX fchan_tg_photos_due ON fchan_comments(photo_retry, at) WHERE photo_file IS NOT NULL;
    CREATE TABLE fchan_comment_photos (
        path TEXT PRIMARY KEY,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
        reply_id INTEGER REFERENCES fchan_replies(id) ON DELETE CASCADE,
        comment_id INTEGER REFERENCES fchan_comments(msg_id) ON DELETE CASCADE,
        n INTEGER NOT NULL DEFAULT 0,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        color TEXT,
        msg INTEGER,
        created_at INTEGER NOT NULL,
        CHECK ((user_id IS NOT NULL) + (reply_id IS NOT NULL) + (comment_id IS NOT NULL) = 1)
    ) STRICT;
    CREATE UNIQUE INDEX fchan_comment_photos_reply ON fchan_comment_photos(reply_id, n);
    CREATE UNIQUE INDEX fchan_comment_photos_tg ON fchan_comment_photos(comment_id);
    CREATE UNIQUE INDEX fchan_comment_photos_msg ON fchan_comment_photos(msg) WHERE msg IS NOT NULL;
    CREATE INDEX fchan_comment_photos_drafts ON fchan_comment_photos(user_id, created_at) WHERE user_id IS NOT NULL;
    CREATE TRIGGER fchan_comment_photo_gone AFTER DELETE ON fchan_comment_photos BEGIN
      INSERT OR IGNORE INTO meta (key, value) VALUES ('fchcpic:' || OLD.path, '1');
      INSERT INTO meta (key, value) SELECT 'fchdrop:' || OLD.msg, unixepoch() || ':photo'
        WHERE OLD.msg IS NOT NULL ON CONFLICT (key) DO UPDATE SET value = value || ':photo'
        WHERE value NOT LIKE '%:photo%';
    END;
    CREATE TRIGGER live_fchan_tg_photo AFTER INSERT ON fchan_comment_photos WHEN NEW.comment_id IS NOT NULL BEGIN
      INSERT INTO live_log (topic, ref) SELECT 'fc', post_id FROM fchan_comments WHERE msg_id = NEW.comment_id;
    END;
    CREATE TRIGGER live_fchan_tg_photo_hidden AFTER UPDATE OF photo_hidden ON fchan_comments
      WHEN NEW.photo_hidden != OLD.photo_hidden AND NEW.body IS NOT NULL BEGIN
      INSERT INTO live_log (topic, ref) VALUES ('fc', NEW.post_id);
    END;
    CREATE TRIGGER fchan_tg_photo_forget AFTER UPDATE OF body ON fchan_comments WHEN NEW.body IS NULL BEGIN
      DELETE FROM fchan_comment_photos WHERE comment_id = NEW.msg_id;
      UPDATE fchan_comments SET photo_file = NULL, photo_source = NULL WHERE msg_id = NEW.msg_id
        AND (photo_file IS NOT NULL OR photo_source IS NOT NULL);
    END;
    """),

    (342, """CREATE TABLE member_marks (  -- a club's word on a member (logic/marks.py)
      org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      quality TEXT NOT NULL,                                   -- marks.QUALITIES
      by_id INTEGER REFERENCES users(id) ON DELETE SET NULL,   -- who marked: kept, never shown to another club
      hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),   -- the member hid it
      taken INTEGER NOT NULL DEFAULT 0 CHECK (taken IN (0, 1)),   -- the club took a hidden one back: kept so it returns hidden
      created_at INTEGER NOT NULL,
      PRIMARY KEY (org_id, user_id, quality)) STRICT;
    CREATE INDEX member_marks_user ON member_marks(user_id);
    -- the member's answer to marks.CONSENT, asked once when applying: yes = other clubs see the shown marks; off by default
    CREATE TABLE mark_consents (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      yes INTEGER NOT NULL CHECK (yes IN (0, 1)),
      at INTEGER NOT NULL) STRICT;
    CREATE TRIGGER member_marks_gone AFTER DELETE ON org_members BEGIN
      DELETE FROM member_marks WHERE org_id = OLD.org_id AND user_id = OLD.user_id;
    END;
    """),

    (343, """-- the pen pal's reveal answers (logic/penpal.py vote): NULL none, 1 show my Telegram if they agree too, 0 no
    ALTER TABLE penpal_pairs ADD COLUMN a_reveal INTEGER CHECK (a_reveal IN (0, 1));
    ALTER TABLE penpal_pairs ADD COLUMN b_reveal INTEGER CHECK (b_reveal IN (0, 1));
    """),

    # a forum post or comment goes out at once; note: the AI's doubt after it ('ai', 'person', 'ad', 'noise'), up till a
    # moderator hides it or dismisses the note (fchannel_post.settle, fchannel_replies.reply_settle)
    (344, """ALTER TABLE fchan_posts ADD COLUMN note TEXT;
    ALTER TABLE fchan_replies ADD COLUMN note TEXT;
    CREATE INDEX fchan_posts_noted ON fchan_posts(id) WHERE note IS NOT NULL;
    CREATE INDEX fchan_replies_noted ON fchan_replies(id) WHERE note IS NOT NULL;
    """),
    (345, """CREATE TABLE outside_events (  -- events held outside KBTU (logic/outside.py): the admin's, from a pasted link
      id INTEGER PRIMARY KEY,
      status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'dropped')),
      title TEXT NOT NULL,
      description TEXT NOT NULL DEFAULT '',
      starts_at INTEGER NOT NULL,
      timed INTEGER NOT NULL CHECK (timed IN (0, 1)),          -- 0: only the day is known
      ends_at INTEGER,
      over_at INTEGER NOT NULL,                                -- when it leaves the list
      place TEXT NOT NULL DEFAULT '',
      url TEXT NOT NULL,                                       -- its registration, or the page about it
      source TEXT NOT NULL,                                    -- the link it was read from
      read_title TEXT NOT NULL,                                -- as it was read there, whatever the form made of it: the
      read_day INTEGER NOT NULL,                               -- same page pasted again brings no second card
      cover_file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
      emoji TEXT NOT NULL,
      color TEXT NOT NULL,
      views INTEGER NOT NULL DEFAULT 0,                        -- opened, once a person a day
      created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
      created_at INTEGER NOT NULL,
      published_at INTEGER) STRICT;
    CREATE INDEX outside_events_ahead ON outside_events(status, over_at);
    CREATE INDEX outside_events_day ON outside_events(starts_at);
    CREATE INDEX outside_events_read ON outside_events(read_day);
    CREATE INDEX outside_events_cover ON outside_events(cover_file_id) WHERE cover_file_id IS NOT NULL;
    CREATE TABLE outside_going (
      event_id INTEGER NOT NULL REFERENCES outside_events(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at INTEGER NOT NULL,
      PRIMARY KEY (event_id, user_id)) STRICT;
    CREATE INDEX outside_going_user ON outside_going(user_id);
    CREATE TABLE outside_opens (  -- today's, for the once-a-day check; the count is outside_events.views
      event_id INTEGER NOT NULL REFERENCES outside_events(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      day INTEGER NOT NULL,
      PRIMARY KEY (event_id, user_id, day)) STRICT;
    CREATE INDEX outside_opens_user ON outside_opens(user_id);
    ALTER TABLE users ADD COLUMN n_outside INTEGER NOT NULL DEFAULT 0;  -- their notices: only for who turned them on
    """),
    # FORUM_GROW (logic/fchannel_hot.py): each student's fixed forum-notice arm and their win-back stages this absence
    (346, """CREATE TABLE forum_notice_state (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      control INTEGER NOT NULL CHECK (control IN (0, 1)),       -- 1: the holdout, no forum notices
      winback_seen INTEGER NOT NULL DEFAULT 0,                  -- the seen_at the stages below belong to
      winback_steps INTEGER NOT NULL DEFAULT 0 CHECK (winback_steps BETWEEN 0 AND 3)  -- bits: day 7 and day 21 tried
    ) STRICT;
    CREATE INDEX fchan_signed_by_user ON fchan_signed(user_id);"""),
    # KBTU App's own org leaves the clubs, search, profiles and News (owner, Dec 24): hidden, nothing removed (as admin_hide_org)
    (347, """INSERT INTO audit_log (action, target, data, at) SELECT 'org_hide', 'org:' || id, '{"hidden": true, "by": "owner"}', unixepoch()
        FROM orgs WHERE slug = 'kbtuapp' AND kind = 'app' AND status = 'active';
    UPDATE orgs SET status = 'hidden' WHERE slug = 'kbtuapp' AND kind = 'app' AND status = 'active';"""),
    # tags left behind by an admin's removal from a club: coming back must not bring its departments with them
    (348, """DELETE FROM member_tags WHERE NOT EXISTS (SELECT 1 FROM org_tags g JOIN org_members m ON m.org_id = g.org_id
        WHERE g.id = member_tags.tag_id AND m.user_id = member_tags.user_id);"""),
    # translations cut inside a word: whole words at once, and back in the translator's queue (queues.ai_next) to be made
    # again to fit; a past event or an older post isn't taken there and keeps the whole words
    (349, _whole_words("events", {"title": 80, "description": 2000}, "lang = NULL, ai_tries = 0", "lang IS NOT NULL")
     + _whole_words("orgs", {"description": 600}, "lang = NULL, ai_tries = 0", "lang IS NOT NULL")
     + _whole_words("posts", {"title": 120, "body": 2000}, """ai_tries = 0, lang = iif(created_at > unixepoch() - 6 * 86400, NULL, lang),
        tr_by = iif(created_at > unixepoch() - 6 * 86400, NULL, tr_by)""", "tr_by = 'ai'")
     + """UPDATE org_roles SET ai_wait = 1, ai_tries = 0 WHERE fixed = 0 AND src IS NOT NULL AND (
        length(name) = 24 AND src != 'ru' AND instr(hand, 'ru') = 0 OR length(name_kk) = 24 AND src != 'kk' AND instr(hand, 'kk') = 0
        OR length(name_en) = 24 AND src != 'en' AND instr(hand, 'en') = 0);"""),
    # once more for the events: while 349's release switched, the container on its way out translated one again with the old cut
    (350, _whole_words("events", {"title": 80, "description": 2000}, "lang = NULL, ai_tries = 0", "lang IS NOT NULL")),
    # the check of comments under events and news (logic/moderation.py): 'check' until the AI answers, then its doubt
    (351, """ALTER TABLE comments ADD COLUMN note TEXT;
    CREATE INDEX comments_noted ON comments(created_at) WHERE note IS NOT NULL;"""),
    # fewer notes (fchannel.doubt): noise and a signed author's words about a person leave the queue; a comment that waited
    # for the AI over a rude word shows, with what note it still has
    (352, """UPDATE fchan_posts SET note = NULL WHERE note = 'noise' OR note = 'person' AND anon = 0;
    UPDATE fchan_replies SET note = NULL WHERE note = 'person' AND id IN (SELECT reply_id FROM fchan_signed WHERE anon = 0);
    -- Studio's "questions waiting" goes by ids: whoever read on past a waiting one hasn't seen it
    UPDATE comment_reads SET last_id = MIN(last_id, (SELECT MIN(c.id) - 1 FROM comments c WHERE c.event_id = comment_reads.event_id
        AND c.note IN ('check', 'person', 'ai') AND c.deleted_at IS NOT NULL))
      WHERE event_id IN (SELECT event_id FROM comments WHERE note IN ('check', 'person', 'ai') AND deleted_at IS NOT NULL);
    UPDATE comments SET deleted_at = NULL WHERE note IN ('check', 'person', 'ai') AND deleted_at IS NOT NULL;
    UPDATE comments SET note = NULL WHERE note = 'person';"""),
    # logic/held.py: a picture taken out but kept for an Undo is refused by /media at once; its addresses are queued here
    # for the CDN's purge (chores.purge_cdn), whichever code hid it
    (353, """CREATE INDEX events_hidden ON events(id) WHERE hidden_at IS NOT NULL;
    CREATE INDEX posts_by_photo ON posts(photo_file_id) WHERE photo_file_id IS NOT NULL;
    CREATE TRIGGER held_event AFTER UPDATE OF hidden_at ON events WHEN OLD.hidden_at IS NULL AND NEW.hidden_at IS NOT NULL BEGIN
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id IN (SELECT NEW.cover_file_id
        UNION SELECT file_id FROM event_slides WHERE event_id = NEW.id UNION SELECT file_id FROM event_covers WHERE event_id = NEW.id
        UNION SELECT file_id FROM event_photos WHERE event_id = NEW.id);
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM videos WHERE id IN (NEW.video_id, NEW.wide_video_id) AND path IS NOT NULL;
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || json_extract(j.value, '$.path'), '1' FROM event_docs d, json_each(d.pages) j WHERE d.event_id = NEW.id;
    END;
    CREATE TRIGGER held_fchan_post AFTER UPDATE OF status ON fchan_posts WHEN OLD.status != 'hidden' AND NEW.status = 'hidden' BEGIN
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM fchan_photos WHERE post_id = NEW.id;
    END;
    CREATE TRIGGER held_post AFTER UPDATE OF hidden_at ON posts WHEN OLD.hidden_at IS NULL AND NEW.hidden_at IS NOT NULL BEGIN
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id = NEW.photo_file_id;
    END;
    CREATE TRIGGER held_report AFTER INSERT ON reports WHEN NEW.target = 'photo' AND (SELECT COUNT(DISTINCT reporter_id) FROM reports
        WHERE target = 'photo' AND target_id = NEW.target_id AND status = 'open') >= 3 BEGIN  -- evextras.PHOTO_HIDE
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id = NEW.target_id;
    END;
    CREATE TRIGGER held_takedown AFTER INSERT ON takedowns WHEN NEW.file_id IS NOT NULL BEGIN
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id = NEW.file_id;
    END;
    CREATE TRIGGER held_org AFTER UPDATE OF status ON orgs WHEN OLD.status != 'hidden' AND NEW.status = 'hidden' BEGIN
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id IN (SELECT cover_file_id FROM events WHERE id IN (SELECT id FROM events WHERE org_id = NEW.id)
        UNION SELECT file_id FROM event_slides WHERE event_id IN (SELECT id FROM events WHERE org_id = NEW.id) UNION SELECT file_id FROM event_covers WHERE event_id IN (SELECT id FROM events WHERE org_id = NEW.id)
        UNION SELECT file_id FROM event_photos WHERE event_id IN (SELECT id FROM events WHERE org_id = NEW.id));
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM videos WHERE path IS NOT NULL
        AND id IN (SELECT video_id FROM events WHERE id IN (SELECT id FROM events WHERE org_id = NEW.id) UNION SELECT wide_video_id FROM events WHERE id IN (SELECT id FROM events WHERE org_id = NEW.id));
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || json_extract(j.value, '$.path'), '1' FROM event_docs d, json_each(d.pages) j WHERE d.event_id IN (SELECT id FROM events WHERE org_id = NEW.id);
      INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id IN (SELECT photo_file_id FROM posts WHERE org_id = NEW.id);
    END;
    -- and what is out already
    INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE id IN (SELECT cover_file_id FROM events WHERE id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden'))
        UNION SELECT file_id FROM event_slides WHERE event_id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden')) UNION SELECT file_id FROM event_covers WHERE event_id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden'))
        UNION SELECT file_id FROM event_photos WHERE event_id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden')));
    INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM videos WHERE path IS NOT NULL
        AND id IN (SELECT video_id FROM events WHERE id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden')) UNION SELECT wide_video_id FROM events WHERE id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden')));
    INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || json_extract(j.value, '$.path'), '1' FROM event_docs d, json_each(d.pages) j WHERE d.event_id IN (SELECT id FROM events WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden'));
    INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM files WHERE kind != 'receipt' AND id IN (SELECT file_id FROM takedowns
      UNION SELECT photo_file_id FROM posts WHERE hidden_at IS NOT NULL OR org_id IN (SELECT id FROM orgs WHERE status = 'hidden')
      UNION SELECT target_id FROM reports WHERE target = 'photo' AND status = 'open' GROUP BY target_id HAVING COUNT(DISTINCT reporter_id) >= 3);
    INSERT OR IGNORE INTO meta (key, value) SELECT 'cdnpurge:' || path, '1' FROM fchan_photos WHERE post_id IN (SELECT id FROM fchan_posts WHERE status = 'hidden');"""),
    # core.next_id's mark for events, before any new one: past every id still named somewhere, a deleted event's too
    (354, """INSERT INTO meta (key, value) SELECT 'seq:events', CAST(COALESCE(MAX(n), 0) AS TEXT) FROM (
        SELECT MAX(id) AS n FROM events
        UNION ALL SELECT MAX(CAST(substr(target, 7) AS INTEGER)) FROM audit_log WHERE target LIKE 'event:%'
        UNION ALL SELECT MAX(target_id) FROM reports WHERE target = 'event'
        UNION ALL SELECT MAX(CAST(substr(ref, instr(ref, ':') + 1) AS INTEGER)) FROM bot_outbox WHERE ref LIKE 'event:%'
          OR kind LIKE 'cohost_%' OR kind LIKE 'santa_%' AND kind NOT IN ('santa_open', 'santa_nudge', 'santa_reported')
          OR kind IN ('team_ask', 'team_ask_yes', 'team_ask_no', 'rate', 'photo_report', 'photo_call', 'comment_question', 'comment_answer',
            'volunteer_yes', 'volunteer_no', 'team_left', 'team_consent', 'team_placed', 'team_removed', 'team_missed', 'leaders_invite',
            'meeting_invite', 'friend_invite', 'u18_leave', 'org_ask', 'end_ask', 'event_reported', 'event_review', 'event_approved',
            'event_returned', 'crew_added', 'meet_call', 'door_open', 'auto_event', 'group_event')
        UNION ALL SELECT MAX(CAST(substr(ref, 10) AS INTEGER)) FROM bot_outbox WHERE kind = 'comment_reply' AND ref LIKE 'cr:event:%'
        UNION ALL SELECT MAX(CAST(substr(ref, 4 + instr(substr(ref, 4), ':')) AS INTEGER)) FROM bot_outbox WHERE kind IN ('santa_open', 'santa_nudge')
      ) WHERE true ON CONFLICT (key) DO UPDATE SET value = excluded.value WHERE CAST(excluded.value AS INTEGER) > CAST(meta.value AS INTEGER);"""),
    # the honor medal is gone (Bug hunter, Idea generator and Vibe coder say it): nothing of it stays on a profile
    (355, """DELETE FROM achievement_grants WHERE code = 'honor';
    DELETE FROM achievement_levels WHERE code = 'honor';
    DELETE FROM grant_links WHERE code = 'honor';
    DELETE FROM link_opens WHERE link = 'aw_honor';
    DELETE FROM bot_outbox WHERE kind = 'achievement' AND ref LIKE 'ach:honor:%';
    UPDATE users SET showcase = trim(replace(',' || showcase || ',', ',honor,', ','), ',') WHERE ',' || showcase || ',' LIKE '%,honor,%';"""),
    # what a Telegram comment holds besides words (tgc_photos.KINDS); the wordless ones already here are asked of Telegram
    # once more by the bot's session (photo_retry -2: tgc_photos._history)
    (356, """ALTER TABLE fchan_comments ADD COLUMN media TEXT;
    UPDATE fchan_comments SET media = 'photo' WHERE photo_file IS NOT NULL OR EXISTS (SELECT 1 FROM fchan_comment_photos WHERE comment_id = msg_id);
    UPDATE fchan_comments SET photo_retry = -2 WHERE body = '' AND gone = 0 AND photo_file IS NULL
      AND NOT EXISTS (SELECT 1 FROM fchan_comment_photos WHERE comment_id = msg_id);"""),
    # the term a saved week is for: every row so far is autumn's. NULL: the previous image wrote it after a rollback, until the nightly forget_past_weeks
    (357, """ALTER TABLE schedule_classes ADD COLUMN term TEXT;
    UPDATE schedule_classes SET term = '2026-fall';"""),
    # Important news (logic/newsfeed.py IMPORTANT): the end of its last day; when it was first marked, kept for the weekly limit
    (358, "ALTER TABLE posts ADD COLUMN important_until INTEGER; ALTER TABLE posts ADD COLUMN important_at INTEGER;"),
    # the Forum's channel beside the app's two (logic/appchats.py); known: which of them Telegram has answered for; and the
    # app's asks to come in: how many times each was drawn, the look that drew it, my answer, whether I came in after
    (359, """ALTER TABLE app_chats ADD COLUMN forum INTEGER NOT NULL DEFAULT 0 CHECK (forum IN (0, 1));
    ALTER TABLE app_chats ADD COLUMN known INTEGER NOT NULL DEFAULT 0;
    CREATE TABLE join_asks (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      kind    TEXT NOT NULL CHECK (kind IN ('channel', 'group', 'forum')),
      look    TEXT NOT NULL CHECK (look IN ('a', 'b')),
      shown   INTEGER NOT NULL DEFAULT 1,
      said    TEXT CHECK (said IN ('go', 'no', 'push')),
      joined  INTEGER NOT NULL DEFAULT 0 CHECK (joined IN (0, 1)),
      at      INTEGER NOT NULL,
      PRIMARY KEY (user_id, kind)
    ) STRICT, WITHOUT ROWID;"""),
    # smart Forum notices (logic/fchannel_notices.py): a student's fixed arm and the picks in a row they left unopened;
    # 346's table never got a row in production
    (360, """DROP TABLE forum_notice_state;
    CREATE TABLE forum_notice_state (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      control INTEGER NOT NULL CHECK (control IN (0, 1)),  -- 1: the fifth that gets none
      unopened INTEGER NOT NULL DEFAULT 0
    ) STRICT;"""),
    # a club's voice in the Forum (logic/fchannel_club.py): the club a post or a comment is signed as; user_id stays its writer's
    (361, """ALTER TABLE fchan_posts ADD COLUMN org_id INTEGER REFERENCES orgs(id);
    ALTER TABLE fchan_signed ADD COLUMN org_id INTEGER REFERENCES orgs(id);"""),
    # Graduates on the Minecraft server: no account to apply with, the club's team adds a nick; the adder's link goes with their account
    (362, """CREATE TABLE mc_graduates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        org_id INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
        nickname TEXT NOT NULL COLLATE NOCASE UNIQUE CHECK (length(nickname) BETWEEN 3 AND 16),
        join_code TEXT NOT NULL UNIQUE,
        added_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
        created_at INTEGER NOT NULL
    );
    CREATE TABLE mc_used_nicks (
        nickname TEXT PRIMARY KEY COLLATE NOCASE CHECK (length(nickname) BETWEEN 3 AND 16)
    ) STRICT, WITHOUT ROWID;
    INSERT INTO mc_used_nicks (nickname) SELECT nickname FROM mc_applications;"""),
    # The owner's named invite links (account.named_link): each counts on a nameless users row, as a student's own link does on
    # theirs. The code lives here, where an older image never matches it, and the triggers keep that row free of medals and bot
    # messages whichever image runs: after a rollback the older one takes it for a student who brought somebody
    (363, """CREATE TABLE named_links (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      name TEXT NOT NULL UNIQUE CHECK (length(name) BETWEEN 1 AND 60),
      code TEXT NOT NULL UNIQUE,
      created_at INTEGER NOT NULL
    ) STRICT;
    CREATE TRIGGER named_links_no_medal BEFORE INSERT ON achievement_levels
      WHEN EXISTS (SELECT 1 FROM named_links WHERE user_id = NEW.user_id) BEGIN SELECT RAISE(IGNORE); END;
    CREATE TRIGGER named_links_no_message BEFORE INSERT ON bot_outbox
      WHEN EXISTS (SELECT 1 FROM named_links WHERE user_id = NEW.user_id) BEGIN SELECT RAISE(IGNORE); END;"""),
    # A translation follows the lifetime of its words, including removals by Telegram moderation and account erasure.
    (364, """CREATE TABLE fchan_tr (
      post_id INTEGER NOT NULL REFERENCES fchan_posts(id) ON DELETE CASCADE,
      kind TEXT NOT NULL CHECK (kind IN ('p', 'r', 'c')),
      id INTEGER NOT NULL,
      lang TEXT NOT NULL CHECK (lang IN ('ru', 'kk', 'en')),
      h BLOB NOT NULL,
      text TEXT NOT NULL,
      PRIMARY KEY (kind, id, lang)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX fchan_tr_post ON fchan_tr(post_id);
    CREATE TABLE tr_uses (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX tr_uses_person ON tr_uses(user_id, at);
    CREATE TRIGGER fchan_tr_post_changed AFTER UPDATE OF body, edit_sync, status, tg_msg, appealed_at ON fchan_posts
      WHEN NEW.body IS NOT OLD.body OR NEW.edit_sync IS NOT NULL AND NEW.edit_sync IS NOT OLD.edit_sync
        OR NEW.status != 'live' OR COALESCE(NEW.tg_msg, 0) <= 0 OR NEW.appealed_at IS NOT NULL BEGIN
      DELETE FROM fchan_tr WHERE post_id = NEW.id AND (kind = 'p' OR NEW.status != 'live'
        OR COALESCE(NEW.tg_msg, 0) <= 0 OR NEW.appealed_at IS NOT NULL);
    END;
    CREATE TRIGGER fchan_tr_reply_changed AFTER UPDATE OF body, status, tg_msg ON fchan_replies
      WHEN NEW.body IS NOT OLD.body OR NEW.status != 'live' OR COALESCE(NEW.tg_msg, 0) <= 0 BEGIN
      DELETE FROM fchan_tr WHERE kind = 'r' AND id = NEW.id;
    END;
    CREATE TRIGGER fchan_tr_reply_deleted AFTER DELETE ON fchan_replies BEGIN
      DELETE FROM fchan_tr WHERE kind = 'r' AND id = OLD.id;
    END;
    CREATE TRIGGER fchan_tr_comment_changed AFTER UPDATE OF body, gone, photo_hidden, photo_source ON fchan_comments
      WHEN NEW.body IS NOT OLD.body OR NEW.gone != 0 OR NEW.photo_hidden != 0 OR NEW.photo_source IS NOT OLD.photo_source BEGIN
      DELETE FROM fchan_tr WHERE kind = 'c' AND id = NEW.msg_id;
    END;
    CREATE TRIGGER fchan_tr_comment_deleted AFTER DELETE ON fchan_comments BEGIN
      DELETE FROM fchan_tr WHERE kind = 'c' AND id = OLD.msg_id;
    END;"""),
    # The deployment boundary is fixed once, even if approval comes later or the switch is toggled.
    (365, "INSERT OR IGNORE INTO meta (key, value) VALUES ('newcomer_notices_since', CAST(strftime('%s', 'now') AS TEXT));"),
    # Comment edits keep their revision and the bot's next attempt, with no edit time in the thread's view.
    (366, """ALTER TABLE fchan_replies ADD COLUMN edit_rev INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE fchan_replies ADD COLUMN edit_sync INTEGER;
    CREATE INDEX fchan_replies_edit_due ON fchan_replies(edit_sync) WHERE edit_sync IS NOT NULL;"""),
    # the birthday card (logic/bday.py): a day and month under its own consent, never a year; the friends' and each chat's
    # yes apart; the chats that asked for the greeting; cards, signatures (a ready wish's number), the greetings sent
    (367, """CREATE TABLE bday (
      user_id    INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      md         TEXT NOT NULL CHECK (md GLOB '[01][0-9]-[0-3][0-9]'),
      consent    TEXT NOT NULL,
      at         INTEGER NOT NULL,
      set_day    INTEGER NOT NULL,
      friends_at INTEGER
    ) STRICT;
    CREATE INDEX bday_md ON bday (md);
    CREATE TABLE bday_chats (
      chat_id INTEGER PRIMARY KEY,
      title   TEXT NOT NULL,
      lang    TEXT NOT NULL CHECK (lang IN ('ru', 'kk', 'en')),
      on_at   INTEGER,
      big     INTEGER NOT NULL CHECK (big IN (0, 1)),
      org_id  INTEGER REFERENCES orgs(id) ON DELETE CASCADE,
      by_user INTEGER REFERENCES users(id) ON DELETE SET NULL
    ) STRICT;
    CREATE TABLE bday_yes (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      chat_id INTEGER NOT NULL,
      big     INTEGER NOT NULL CHECK (big IN (0, 1)),
      at      INTEGER NOT NULL,
      wrote   INTEGER,
      PRIMARY KEY (user_id, chat_id)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX bday_yes_chat ON bday_yes (chat_id);
    CREATE TABLE bday_cards (
      id      INTEGER PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      day     INTEGER NOT NULL,
      told    INTEGER NOT NULL DEFAULT 0 CHECK (told IN (0, 1)),
      UNIQUE (user_id, day)
    ) STRICT;
    CREATE INDEX bday_cards_day ON bday_cards (day);
    CREATE TABLE bday_signs (
      card_id INTEGER NOT NULL REFERENCES bday_cards(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      wish    INTEGER NOT NULL,
      at      INTEGER NOT NULL,
      PRIMARY KEY (card_id, user_id)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX bday_signs_user ON bday_signs (user_id);
    CREATE TABLE bday_posts (
      id         INTEGER PRIMARY KEY,
      chat_id    INTEGER NOT NULL,
      day        INTEGER NOT NULL,
      big        INTEGER NOT NULL CHECK (big IN (0, 1)),
      lang       TEXT NOT NULL,
      key        TEXT NOT NULL UNIQUE,
      message_id INTEGER,
      redo       INTEGER NOT NULL DEFAULT 0 CHECK (redo IN (0, 1)),
      UNIQUE (chat_id, day)
    ) STRICT;
    CREATE TABLE bday_named (
      post_id INTEGER NOT NULL REFERENCES bday_posts(id) ON DELETE CASCADE,
      card_id INTEGER NOT NULL REFERENCES bday_cards(id) ON DELETE CASCADE,
      PRIMARY KEY (post_id, card_id)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX bday_named_card ON bday_named (card_id);
    CREATE TABLE bday_quiet (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      no      INTEGER NOT NULL DEFAULT 0 CHECK (no IN (0, 1)),
      until   INTEGER NOT NULL DEFAULT 0
    ) STRICT;"""),
    # Official corrections preserve group IDs; author attribution is erased independently.
    (368, """CREATE TABLE spring_options (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      term TEXT NOT NULL,
      code TEXT NOT NULL,
      subject TEXT NOT NULL,
      group_name TEXT NOT NULL,
      meetings TEXT NOT NULL CHECK (json_valid(meetings)),
      identity TEXT NOT NULL UNIQUE,
      author_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
      created_at INTEGER NOT NULL,
      official INTEGER NOT NULL DEFAULT 0 CHECK (official IN (0, 1)),
      hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1))
    ) STRICT;
    CREATE INDEX spring_options_subject ON spring_options (term, code, hidden, official DESC, id);
    CREATE INDEX spring_options_page ON spring_options (term, hidden, official DESC, id);
    CREATE INDEX spring_options_author ON spring_options (author_id, code, created_at);
    CREATE TABLE spring_reports (
      option_id INTEGER NOT NULL REFERENCES spring_options(id) ON DELETE CASCADE,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      created_at INTEGER NOT NULL,
      PRIMARY KEY (option_id, user_id)
    ) STRICT, WITHOUT ROWID;
    CREATE INDEX spring_reports_user ON spring_reports (user_id, created_at);
    CREATE TABLE spring_plans (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      term TEXT NOT NULL,
      subjects TEXT NOT NULL CHECK (json_valid(subjects)),
      main TEXT NOT NULL CHECK (json_valid(main)),
      spare TEXT NOT NULL CHECK (json_valid(spare)),
      revision INTEGER NOT NULL DEFAULT 1,
      updated_at INTEGER NOT NULL,
      PRIMARY KEY (user_id, term)
    ) STRICT, WITHOUT ROWID;
    CREATE TABLE spring_consents (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL
    ) STRICT;
    ALTER TABLE schedule_classes ADD COLUMN exact_end INTEGER NOT NULL DEFAULT 0;
    """),
    # Fresh moderation rounds and timetable generations retain no second copy of anyone's classes.
    (369, """ALTER TABLE spring_options ADD COLUMN report_epoch INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE spring_reports ADD COLUMN epoch INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE schedule_classes ADD COLUMN applied_at INTEGER;
    ALTER TABLE users ADD COLUMN schedule_revision INTEGER NOT NULL DEFAULT 0;
    CREATE TRIGGER schedule_revision_insert AFTER INSERT ON schedule_classes BEGIN
      UPDATE users SET schedule_revision = schedule_revision + 1 WHERE id = NEW.user_id;
    END;
    CREATE TRIGGER schedule_revision_update AFTER UPDATE ON schedule_classes BEGIN
      UPDATE users SET schedule_revision = schedule_revision + 1 WHERE id IN (OLD.user_id, NEW.user_id);
    END;
    CREATE TRIGGER schedule_revision_delete AFTER DELETE ON schedule_classes BEGIN
      UPDATE users SET schedule_revision = schedule_revision + 1 WHERE id = OLD.user_id;
    END;"""),
    # A directed permission belongs to this friendship, never to a saved Telegram handle.
    (370, """ALTER TABLE users ADD COLUMN friends_write INTEGER NOT NULL DEFAULT 0 CHECK (friends_write IN (0, 1));
    CREATE TABLE friend_contacts (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      asker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      a INTEGER NOT NULL,
      b INTEGER NOT NULL,
      status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'yes', 'no')),
      created_at INTEGER NOT NULL,
      answered_at INTEGER,
      UNIQUE (asker_id, owner_id),
      CHECK (a = min(asker_id, owner_id) AND b = max(asker_id, owner_id) AND a < b),
      FOREIGN KEY (a, b) REFERENCES friendships(a, b) ON DELETE CASCADE
    ) STRICT;
    CREATE INDEX friend_contacts_pair ON friend_contacts (a, b);
    CREATE INDEX friend_contacts_owner ON friend_contacts (owner_id, status);
    CREATE TABLE friend_contact_attempts (
      id INTEGER PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL
    ) STRICT;
    CREATE INDEX friend_contact_attempts_user ON friend_contact_attempts (user_id, at);
    CREATE INDEX friend_contact_attempts_owner ON friend_contact_attempts (owner_id);
    CREATE TABLE friend_contact_holds (
      asker_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL,
      PRIMARY KEY (asker_id, owner_id)
    ) STRICT;
    CREATE INDEX friend_contact_holds_owner ON friend_contact_holds (owner_id);
    CREATE TRIGGER friend_contacts_notice_delete AFTER DELETE ON friend_contacts BEGIN
      DELETE FROM bot_outbox WHERE kind IN ('friend_contact_ask', 'friend_contact_yes') AND ref = 'fc:' || OLD.id;
    END;
    CREATE TRIGGER friend_contacts_block AFTER INSERT ON blocks BEGIN
      DELETE FROM friend_contacts WHERE a = min(NEW.user_id, NEW.blocked_id) AND b = max(NEW.user_id, NEW.blocked_id);
    END;
    CREATE TRIGGER friend_contacts_block_move AFTER UPDATE OF user_id, blocked_id ON blocks BEGIN
      DELETE FROM friend_contacts WHERE a = min(NEW.user_id, NEW.blocked_id) AND b = max(NEW.user_id, NEW.blocked_id);
    END;
    CREATE TRIGGER friend_contacts_telegram_change AFTER UPDATE OF tg_id ON users
      WHEN NEW.tg_id != OLD.tg_id BEGIN
      DELETE FROM friend_contacts WHERE asker_id = OLD.id OR owner_id = OLD.id;
      UPDATE users SET friends_write = 0 WHERE id = OLD.id AND friends_write = 1;
    END;"""),
    # my timetable from pictures (logic/timetable_photo.py): my yes, and each picture read with what it said until I save it
    (371, """CREATE TABLE timetable_yes (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL) STRICT;
    CREATE TABLE timetable_reads (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      at INTEGER NOT NULL,
      pending INTEGER NOT NULL DEFAULT 0 CHECK (pending IN (0, 1)),
      sent INTEGER NOT NULL DEFAULT 0 CHECK (sent IN (0, 1)),
      schedule_revision INTEGER NOT NULL,
      draft TEXT) STRICT;
    CREATE INDEX timetable_reads_user ON timetable_reads (user_id, at);
    CREATE INDEX timetable_reads_at ON timetable_reads (at);
    CREATE TABLE timetable_read_budget (at INTEGER NOT NULL) STRICT;
    CREATE INDEX timetable_read_budget_at ON timetable_read_budget (at);
    CREATE TRIGGER timetable_read_reserved AFTER INSERT ON timetable_reads BEGIN
      INSERT INTO timetable_read_budget (at) VALUES (NEW.at);
    END;"""),
    (372, "ALTER TABLE fchan_posts ADD COLUMN keep_until INTEGER;"),  # another day on top, asked for by its author
    (373, """ALTER TABLE join_asks ADD COLUMN offer_at INTEGER;
    ALTER TABLE join_asks ADD COLUMN offer_shown INTEGER NOT NULL DEFAULT 0 CHECK (offer_shown IN (0, 1));
    ALTER TABLE join_asks ADD COLUMN offer_said TEXT CHECK (offer_said IN ('go', 'no'));
    ALTER TABLE join_asks ADD COLUMN offer_joined INTEGER NOT NULL DEFAULT 0 CHECK (offer_joined IN (0, 1));
    CREATE TRIGGER app_chats_telegram_change AFTER UPDATE OF tg_id ON users
      WHEN NEW.tg_id != OLD.tg_id BEGIN
      DELETE FROM app_chats WHERE user_id = OLD.id;
    END;"""),
    # Sign in to GPA Quest (logic/gpaquest.py): my yes and the number made for that game alone, gone together, and with
    # the student behind them (unlinked, or the account confirmed as another student)
    (374, """CREATE TABLE gpaquest_people (
      user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      sub TEXT NOT NULL UNIQUE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL) STRICT;
    CREATE TRIGGER gpaquest_student_changed AFTER UPDATE OF student_id ON students WHEN OLD.student_id IS NOT NEW.student_id BEGIN
      DELETE FROM gpaquest_people WHERE user_id = OLD.user_id;
    END;
    CREATE TRIGGER gpaquest_student_gone AFTER DELETE ON students BEGIN
      DELETE FROM gpaquest_people WHERE user_id = OLD.user_id;
    END;"""),
    # Hot reads: volunteer membership, action-scoped audit reads and LIKE prefixes (ASCII case-insensitive).
    # NOCASE preserves LIKE's existing matches, including account deletion's wildcard suffixes.
    (375, """CREATE INDEX vol_expected_by_vol ON vol_expected(vol_id);
    CREATE INDEX audit_by_action ON audit_log(action);
    CREATE INDEX meta_by_prefix ON meta(key COLLATE NOCASE);
    CREATE INDEX outbox_unscrubbed ON bot_outbox(send_after)
      WHERE payload NOT IN ('{}', '{"p":1}') AND (sent_at IS NOT NULL OR error IS NOT NULL);
    CREATE INDEX outbox_device_old ON bot_outbox(send_after)
      WHERE kind IN ('android_welcome', 'app_broadcast');"""),
    # GPA Quest's notices (logic/gpaquest_notices.py): one main switch and one per kind, all on; the yes gone (taken
    # back, the student unlinked, the account deleted): its notices, the other player's name in them, go too
    (376, """ALTER TABLE users ADD COLUMN n_gpaquest INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE users ADD COLUMN n_gq_duel INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE users ADD COLUMN n_gq_clan INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE users ADD COLUMN n_gq_friend INTEGER NOT NULL DEFAULT 1;
    ALTER TABLE users ADD COLUMN n_gq_streak INTEGER NOT NULL DEFAULT 1;
    CREATE TRIGGER gpaquest_notices_gone AFTER DELETE ON gpaquest_people BEGIN
      DELETE FROM bot_outbox WHERE user_id = OLD.user_id AND kind IN ('gq_duel', 'gq_clan', 'gq_friend', 'gq_streak');
    END;"""),
    (377, """CREATE TABLE gpaquest_codes (
      digest BLOB PRIMARY KEY,
      user_id INTEGER NOT NULL REFERENCES gpaquest_people(user_id) ON DELETE CASCADE,
      session BLOB NOT NULL REFERENCES web_sessions(digest) ON DELETE CASCADE,
      challenge TEXT NOT NULL,
      expires_at INTEGER NOT NULL) STRICT;
    CREATE INDEX gpaquest_codes_user ON gpaquest_codes(user_id);
    CREATE INDEX gpaquest_codes_session ON gpaquest_codes(session);
    CREATE INDEX gpaquest_codes_expires ON gpaquest_codes(expires_at);"""),
    (378, """ALTER TABLE events ADD COLUMN create_key TEXT;
    CREATE UNIQUE INDEX events_create_key ON events(org_id, created_by, create_key) WHERE create_key IS NOT NULL;"""),
    (379, """ALTER TABLE posts ADD COLUMN create_key TEXT;
    CREATE UNIQUE INDEX posts_create_key ON posts(org_id, author_id, create_key) WHERE create_key IS NOT NULL;"""),
    # Sign in with KBTU App (logic/oidc.py): my yes and number per outside app (GPA Quest keeps gpaquest_people), gone
    # with the student as GPA Quest's; codes kept as digests, spent ones until their minute ends (the rate limits count them)
    (380, """CREATE TABLE signin_people (
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      app TEXT NOT NULL,
      sub TEXT NOT NULL UNIQUE,
      version TEXT NOT NULL,
      at INTEGER NOT NULL,
      PRIMARY KEY (user_id, app)) STRICT;
    CREATE TABLE signin_codes (
      digest BLOB PRIMARY KEY,
      app TEXT NOT NULL,
      user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
      session BLOB NOT NULL REFERENCES web_sessions(digest) ON DELETE CASCADE,
      redirect_uri TEXT NOT NULL,
      challenge TEXT,
      nonce TEXT,
      profile INTEGER NOT NULL,
      auth_time INTEGER,
      at INTEGER NOT NULL,
      expires_at INTEGER NOT NULL,
      spent INTEGER NOT NULL DEFAULT 0) STRICT;
    CREATE INDEX signin_codes_user ON signin_codes(user_id, at);
    CREATE INDEX signin_codes_app ON signin_codes(app, at);
    CREATE INDEX signin_codes_session ON signin_codes(session);
    CREATE INDEX signin_codes_expires ON signin_codes(expires_at);
    CREATE TRIGGER signin_student_changed AFTER UPDATE OF student_id ON students WHEN OLD.student_id IS NOT NEW.student_id BEGIN
      DELETE FROM signin_people WHERE user_id = OLD.user_id;
    END;
    CREATE TRIGGER signin_student_gone AFTER DELETE ON students BEGIN
      DELETE FROM signin_people WHERE user_id = OLD.user_id;
    END;"""),
    # a list's rows often lack a column: once ANALYZE counts those NULLs as one huge value, /api/me's
    # claims._waiting walked every pending row; without the NULLs each identifier is a lookup again
    (381, """DROP INDEX pending_claims_by_tg;
    DROP INDEX pending_claims_by_username;
    DROP INDEX pending_claims_by_phone;
    DROP INDEX pending_claims_by_sid;
    CREATE INDEX pending_claims_by_tg ON pending_claims(tg_id) WHERE tg_id IS NOT NULL;
    CREATE INDEX pending_claims_by_username ON pending_claims(username) WHERE username IS NOT NULL;
    CREATE INDEX pending_claims_by_phone ON pending_claims(phone) WHERE phone IS NOT NULL;
    CREATE INDEX pending_claims_by_sid ON pending_claims(student_id) WHERE student_id IS NOT NULL;"""),
]

# Two merges once took the same number and prod skipped the second (Dec 24): such a build never starts, the last good one stays up
if [n for n, _ in MIGRATIONS] != list(range(BASE + 1, BASE + 1 + len(MIGRATIONS))):
    raise RuntimeError("migration numbers repeat or skip")
