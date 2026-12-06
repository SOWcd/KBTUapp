# Import lists with "Is this you?" (#845)

Org lists become profile fields only after the student's own Yes. v1 replaces `profile_suggestions`
(`logic/phonesuggest.py`: CLI upload, name check, 30-day expiry).

## 1. Flow

1. An admin uploads `.xlsx` or `.csv` (`xlsx.py`). Allowed columns: Telegram id, `@username` (stored lowercase, no
   `@`), phone (`kz_phone`: `8 701…` and `+7 701…` both become `+7XXXXXXXXXX`), student id, first and last name, team,
   Instagram handle. Any other column rejects the file.
2. Matching, strongest first: `users.tg_id`, `tg_username`, `students.phone`, `students.student_id`. A name never
   matches alone; when a row has a name, it must also be the account's (`prefill_mine`), or the row waits.
3. A match binds the row to that `user_id`. An unmatched row waits until `/api/me` sees a matching identifier.
4. One quiet card on Profile (no push, no bot message): "This list from <Org> has data about you: <fields>. Is this
   you / add it to your profile?" **Yes / No / Not me**.
5. Only **Yes** writes anything (with the feature's own `CONSENT`); see the lifecycle below.

## 2. Data model and lifecycle

```sql
CREATE TABLE import_batches (            -- the audit trail: kept, holds no row's data
  id         INTEGER PRIMARY KEY,
  org_id     INTEGER NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  admin_id   INTEGER REFERENCES users(id) ON DELETE SET NULL,
  sheet      TEXT NOT NULL,              -- file and sheet name
  sha256     BLOB NOT NULL UNIQUE,       -- the same file twice is refused
  n_rows     INTEGER NOT NULL,
  created_at INTEGER NOT NULL
) STRICT;
CREATE TABLE pending_claims (
  id          INTEGER PRIMARY KEY,
  batch_id    INTEGER NOT NULL REFERENCES import_batches(id) ON DELETE CASCADE,
  user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,  -- bound on match; NULL while waiting
  tg_id       INTEGER,
  username    TEXT,                      -- lowercase, no @
  phone       TEXT,                      -- +7XXXXXXXXXX
  student_id  TEXT,
  first_name  TEXT, last_name TEXT,      -- a check on a match, never a key
  fields      TEXT NOT NULL DEFAULT '{}',  -- JSON the card offers; '{}' once answered
  status      TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
  created_at  INTEGER NOT NULL,
  answered_at INTEGER,
  CHECK (tg_id IS NOT NULL OR username IS NOT NULL OR phone IS NOT NULL OR student_id IS NOT NULL)
) STRICT;
```

- **Pending rows never expire.** No sweep touches them.
- **Not me**: `DELETE` of the row in the same transaction; nothing kept.
- **No**: `status = 'declined'`, `fields = '{}'`; the row stays only so it is never shown again.
- **Yes**: fields written, then `status = 'accepted'`, `fields = '{}'`.
- Deleting an account deletes its rows and the unbound rows matching its identifiers (`_DEL_GONE`).

## 3. Edge cases

- **Wrong person.** A typo or a recycled `@username` can point at a stranger. The row binds to the immutable tg id
  on match, so a username that later changes hands carries nothing; a username-only match also needs the name check.
- **Shared or club accounts.** An identifier on rows with different names in one batch is dropped.
- **Typos.** Exact matching after normalisation only. A typo stays unmatched; no fuzzy matching.
- **Duplicate names.** Never a key: two rows with one name stay unmatched without an identifier.
- **Minors.** Some freshmen are 17, with limited capacity (Civil Code Art. 22); 94-V lets a legal representative
  consent (Arts. 7(1), 8) and policy §12 asks under-18 users for a parent's consent where the law requires it. So the
  whitelist holds only directory and club fields, and only the student's own tap attaches anything.
- **Many sheets.** One card per row, each naming its org; at most 3 cards shown, oldest first.
- **Conflicting values.** Never overwrite silently: a filled field shows "<new> instead of <current>", and Yes
  replaces it. Between pending rows, the latest Yes wins.

## 4. Consent and law (Law No. 94-V of 21 May 2013)

**Card** (production: `ru`, `kk`, `en` via `node tools/i18n.mjs add`):
> This list from **<Org>** has data about you: **phone, school**. Is this you? Add it to your profile?
> [Yes] [No] [Not me] — Nothing is added until you tap Yes. Not me deletes it at once.

**Privacy policy, section 2 "Sign-in, profile and lists"** (Russian binding, written there first):
> Student organisations may give us lists that mention you; we show a row only to the account it matches, add it to
> your profile only after you tap Yes, and delete it at once if you tap Not me.

**Who is responsible.**
- *The org* is the owner/operator of its own list (Art. 1 items 9-10) and needs its members' consent to collect it
  (Art. 7(1)); a club roster fits none of Art. 9's no-consent cases.
- *KBTU App's operator* (policy §1) processes rows only to ask: Art. 7 bars use beyond a predetermined goal. Yes is
  consent in electronic form (Art. 8(1)), recorded with its version. Withdrawal (Art. 8(7), Art. 24): profile edit
  and account deletion.
- Only the matched account sees a row (Art. 11, confidentiality). Storage lasts until the goal, an answer, is met
  (Art. 12(2)). Data held without consent is destroyed (Art. 18(1)(3-1)): Not me deletes at once, well inside
  Art. 8(7)'s 15 working days, as Art. 25's operator duties require.

## 5. Abuse

- **No existence oracle.** The upload replies only "N rows saved; rows 4, 17 malformed (reason)". The Admin sheet
  never shows matches or answers; no reply changes with whether an account exists or what anyone tapped. A scraped
  list reveals nothing.
- **Who.** `users.role = 'admin'` only, uploading for a named org.
- **Limits** (inside `db.tx`, `ApiError("rate_limited", ...)`): 2,000 rows per file; 3 files per org per 86,400 s;
  10 pending rows per person, extra rows dropped silently.
- **Columns.** The whitelist keeps health, religion, biometrics and IIN out.
- **Audit.** `import_batches` keeps uploader, org, time, row count and hash, plus an `audit_log` line
  `claims_upload`; no row data survives Not me.

## 6. The 2-day v1

**Day 1.** One migration: both tables; `profile_suggestions` rows moved in (one batch per event) and the table
dropped. Parser with the whitelist, `kz_phone`, the limits. Exact matching on all four identifiers plus the name
check; binding in `/api/me`; `_DEL_GONE`. Tests: Not me deletes, No never re-asks, a recycled username binds
nothing, the reply is identical for a known and an unknown phone.

**Day 2.** Admin sheet upload (file, org picker, count reply); the optimistic Profile card in three languages.
Fields: phone, school, year (the profile already stores them).

**v2:** team and Instagram (no profile field yet), fuzzy matching, a bulk merge UI, self-serve upload by club
presidents, a keyed-hash block list so Not me survives a re-upload of an edited file.

**For the maintainer.** Dropping the 30-day expiry of `profile_suggestions` follows the owner rule; confirm. Should
cards wait until a profile's age is known?
