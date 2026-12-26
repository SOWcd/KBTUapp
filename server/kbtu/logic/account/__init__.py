"""Me: the profile, settings, the Microsoft sign-in, my photo, my schedule, deleting my data.
One module per area; every name is re-exported here, so callers keep writing logic.account.<name>.
Tests that swap a function swap it in the module that calls it (account.deletion._deletion_log)."""
# ruff: noqa: F401
from .consents import (accepted, ai_on, CONSENT, consent, CONSENT_VOL, dm_on, keep_me, LEGACY_VOL_POLICY, on_policy,
                       PREVIOUS)
from .signin import (dmp_bind, dmp_greeted, dmp_ids, dmp_listed, _DMP_MINE, id_clash, ms_apply, ms_check, ms_claim,
                     MS_CLAIM_TTL, ms_hold, MS_KEEP, ms_link, ms_move, ms_move_cancel, ms_move_offer, ms_move_pending, ms_pending, ms_release, ms_remember, ms_sweep, refer,
                     SID_WAIT, staff_ok, staff_row)
from .prefill import (_fill_lat, _from_list, LAT_COLS, _LAT_WORD, latin_from_ms, latin_names, norm_sid, PREFILL_COLS,
                      prefill_import, PREFILL_KEEP, prefill_mine, prefill_rest_import, _prefill_sort, SID_LOOKS,
                      SID_SHAPE, _text, _ZERO)
from .me_page import (_channel, lent_studio, me, _membership, PLATFORMS, _play_seen, _roster_mine, roster_requests,
                      seen_platform, SETTINGS, SUPPORT, support, WELCOME)
from .badges import (ARCHIVE, creator_look, FRAMES, LANYARD_NAMES, LANYARDS, _LIST, _my_school_org, _NAMES, _norm,
                     _one_off, _qr_code, _SCHOOL_ALIAS, SCHOOL_LANYARDS, school_slug, _skin, _skin_ok, SKINNED)
from .settings import (CITY_RE, drop_my_photo, _drop_photo, _drop_unused, _FILE_REFS, _FILE_USED, fix_identity, FIXABLE,
                       ONCE, set_photo, sid_tries, _spend, _Taken, trim_covers, UNUSED_COVERS, update_me, _update_me)
from .deletion import (ask_delete, _DEL_GONE, _DEL_KEEP, delete_due, delete_info, delete_me, DELETE_WAIT,
                       drain_deleted_files, _hand_over, _may_delete, _paid_ahead, _placeholder, _user_fks)
from .journal import (_certificate_log, _certificate_state, _deletion_hash, _deletion_log, DELETION_LOG_DAYS,
                      _durable_text, _journal, _prune_deletion_log, _replay_certificates, _salt,
                      seed_certificate_revocations)
from .schedules import (_at, _BY_NAME, _BY_PLACE, class_ends, drop_my_schedule, forget_past_weeks, _merge, my_term, my_week, _names, _pair, PAIR_MAX, _room,
                        save_schedule, sched_langs, schedule, week_terms, _who)
from .replay import replay_deletions  # last: it imports deletion and journal, which need not import each other
