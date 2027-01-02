"""Chess Larpers permissions, concurrent admissions, fixtures, tie-breaks and engine results."""
import dataclasses
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from helpers import delete_now, env, login, set_clock, tma  # noqa: F401  (env is a fixture)
from kbtu import app, db
from kbtu.logic import chess, chess_tournament as tournaments, core

BASE = "/api/chess/tournaments"


@pytest.fixture
def on(env):  # noqa: F811
    """ENABLE_CHESS_TOURNAMENTS is off by default; these tests switch it on."""
    cfg = dataclasses.replace(env[1], enable_chess_tournaments=True)
    return TestClient(app.create(cfg)), cfg


def setup(c, cfg):
    ids = {i: login(c, i, name)["id"] for i, name in enumerate(("alina", "dana", "arin", "sasha", "adil", "daniyar"), 101)}
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO friendships (a, b, created_at) VALUES (?, ?, 1)", (ids[101], ids[103]))
    for slug in ("chesslarpers", "other_club"):
        org = con.execute("""INSERT INTO orgs (slug, kind, name, short, emoji, created_at)
            VALUES (?, 'club', ?, 'Chess', 'chess', 1)""", (slug, slug)).lastrowid
        president = ids[101 if slug == "chesslarpers" else 104]
        con.execute("INSERT INTO org_members (org_id, user_id, role, joined_at) VALUES (?, ?, 'president', 1)",
                    (org, president))
        local = (("Tech Lead", 102), ("Member", 105), ("Head of Tournaments", 106))
        other = (("Head of Tournaments", 103),)
        for title, tg in local if slug == "chesslarpers" else other:
            role = con.execute("""INSERT INTO org_roles (org_id, name, color, level, created_at)
                VALUES (?, ?, 'blue', 'member', 1)""", (org, title)).lastrowid
            con.execute("INSERT INTO org_members (org_id, user_id, role, role_id, joined_at) VALUES (?, ?, 'member', ?, 1)",
                        (org, ids[tg], role))
    con.close()
    for tg in ids:
        c.put("/api/chess/player", headers=tma(tg), json={"consent": "chess1"}).raise_for_status()
    return ids


def create(c, tg=101, format="round_robin", capacity=8, legs=1, invited=None):
    body = dict(name="Private tournament title", format=format, capacity=capacity, control="5+3", legs=legs, invited=[{"id": uid} for uid in invited or []])
    return c.post(BASE, headers=tma(tg), json=body)


def page(c, code, tg=101):
    response = c.get(f"{BASE}/{code}", headers=tma(tg))
    response.raise_for_status()
    return response.json()


def join(c, code, tg):
    return c.put(f"{BASE}/{code}/application", headers=tma(tg), json={"consent": tournaments.JOIN_CONSENT})


def decide(c, code, uid, accept=True, tg=101):
    return c.put(f"{BASE}/{code}/applications/{uid}", headers=tma(tg), json={"accept": accept})


def start(c, code, people, ids):
    for tg in people:
        join(c, code, tg).raise_for_status()
        decide(c, code, ids[tg]).raise_for_status()
    return c.post(f"{BASE}/{code}/start", headers=tma(101)).raise_for_status().json()


def make_tie(c, code, need):
    body = {k: need[k] for k in ("target", "after")}
    return c.post(f"{BASE}/{code}/tie-break", headers=tma(101), json=body).raise_for_status().json()


def play(c, code, slot, ids, winner=None):
    players = {uid: tg for tg, uid in ids.items()}
    route = f"{BASE}/{code}/games/{slot['id']}/ready"
    w, b = players[slot["white"]], players[slot["black"]]
    assert c.put(route, headers=tma(w)).raise_for_status().json()["game"] is None
    game = c.put(route, headers=tma(b)).raise_for_status().json()["game"]
    assert c.put(route, headers=tma(b)).raise_for_status().json()["game"] == game
    path = f"/api/chess/games/{game}"
    g = c.get(path, headers=tma(w)).raise_for_status().json()
    assert g["side"] == "w" and g["tournament"] and not g["ranked"]

    def act(tg, action, move=None):
        nonlocal g
        g = c.post(f"{path}/{action}", headers=tma(tg), json={"version": g["version"], "ply": len(g["moves"]), "move": move}).raise_for_status().json()

    act(w, "move", "e2e4")
    act(b, "move", "e7e5")
    if winner is None:
        act(w, "draw")
        act(b, "draw")
        assert g["result"] == "draw"
    else:
        act(b if winner == w else w, "resign")
        assert g["result"] == ("w" if winner == w else "b")
    return game


def test_knockout_games_alternate_colors_and_all_count_before_advancing(on):
    c, cfg = on
    ids = setup(c, cfg)
    assert create(c, legs=3).status_code == 400
    assert create(c, format="knockout", legs=11).status_code == 400
    t = create(c, format="knockout", legs=3).raise_for_status().json()
    assert t["legs"] == 3
    code = t["code"]
    bracket = start(c, code, (102, 103, 105, 106), ids)
    first, second, final = bracket["matches"]
    assert [g["white"] for g in first["games"]] == [first["a"], first["b"], first["a"]]
    players = {uid: tg for tg, uid in ids.items()}
    for slot in first["games"][:2]:
        play(c, code, slot, ids, winner=players[first["a"]])
    current = page(c, code)
    assert current["matches"][0]["score"] == [2, 0]
    assert not current["matches"][0]["done"]
    assert current["matches"][2]["a"] is None
    play(c, code, first["games"][2], ids)
    assert page(c, code)["matches"][0]["score"] == [2.5, 0.5]
    for slot in second["games"]:
        play(c, code, slot, ids, winner=players[second["b"]])
    final = next(m for m in page(c, code)["matches"] if m["id"] == final["id"])
    assert (final["a"], final["b"], len(final["games"])) == (first["a"], second["b"], 3)


def test_archive_can_be_cleared_during_tournament_and_expires_after_finish(on, monkeypatch):
    c, cfg = on
    ids = setup(c, cfg)
    now = core.now()
    set_clock(monkeypatch, lambda: now)
    code = create(c, legs=2).raise_for_status().json()["code"]
    match = start(c, code, (103, 105), ids)["matches"][0]  # not organizers
    players = {uid: tg for tg, uid in ids.items()}
    first, second = match["games"]
    winner = players[match["a"]]
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO chess_ratings (user_id, mode, rating, played) VALUES (?, 'blitz', 1275, 12)", (ids[winner],))
    con.close()
    gid = play(c, code, first, ids, winner=winner)
    game_url = f"/api/chess/games/{gid}"
    assert page(c, code)["recordings"] == 1
    archive_url = f"{BASE}/{code}/archive"
    assert c.delete(archive_url, headers=tma(winner)).status_code == 403

    ready_url = f"{BASE}/{code}/games/{second['id']}/ready"
    for color in ("white", "black"):
        active = c.put(ready_url, headers=tma(players[second[color]])).raise_for_status().json()["game"]
    cleared = c.delete(archive_url, headers=tma(101)).raise_for_status().json()
    assert cleared["recordings"] == 0
    assert cleared["matches"][0]["score"] == [1, 0]
    assert c.get(game_url, headers=tma(winner)).status_code == 404
    active_url = f"/api/chess/games/{active}"
    assert c.get(active_url, headers=tma(winner)).raise_for_status().json()["result"] is None
    loser = players[match["b"]]
    c.post(f"{active_url}/resign", headers=tma(loser), json={"version": 1, "ply": 0}).raise_for_status()
    end = page(c, code)
    assert end["state"] == "finished" and end["winner"] == ids[winner]
    assert end["recordings"] == 1 and end["expiresAt"] == now + tournaments.ARCHIVE_LIFE

    now += tournaments.ARCHIVE_LIFE - 1
    con = db.connect(cfg.db_path)
    chess.sweep(con)
    assert c.get(active_url, headers=tma(winner)).status_code == 200
    now += 1
    chess.sweep(con)
    assert c.get(active_url, headers=tma(winner)).status_code == 404
    assert c.get(f"{BASE}/{code}", headers=tma(101)).status_code == 404
    assert con.execute("SELECT COUNT(*) FROM chess_tournaments").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM chess_tournament_games").fetchone()[0] == 0
    rating = c.get("/api/chess", headers=tma(winner)).raise_for_status().json()["ratings"]["blitz"]
    assert rating == {"rating": 1275, "played": 12}
    con.close()


def test_watch_permissions_live_updates_and_archived_moves(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c, legs=2).raise_for_status().json()["code"]
    tournament = start(c, code, (102, 103, 106), ids)
    match = next(m for m in tournament["matches"] if {m["a"], m["b"]} == {ids[102], ids[103]})
    first, second = match["games"]
    players = {uid: tg for tg, uid in ids.items()}

    def ready(slot, w_watch, b_watch):
        w, b = players[slot["white"]], players[slot["black"]]
        route = f"{BASE}/{code}/games/{slot['id']}/ready"
        for tg, consent in ((w, w_watch), (b, b_watch)):
            game = c.put(route, headers=tma(tg), json={"watch": consent}).raise_for_status().json()["game"]
        return game, w, b

    game, white, black = ready(first, True, False)
    private_url = f"/api/chess/games/{game}"
    assert c.get(private_url, headers=tma(101)).status_code == 404
    assert next(m for m in page(c, code)["matches"] if m["id"] == match["id"])["games"][0]["game"] is None
    c.post(f"{private_url}/resign", headers=tma(white), json={"version": 1, "ply": 0}).raise_for_status()

    game, white, black = ready(second, True, True)
    url = f"/api/chess/games/{game}"
    assert next(m for m in page(c, code)["matches"] if m["id"] == match["id"])["games"][1]["game"] == game
    assert c.get(url, headers=tma(104)).status_code == 404
    assert c.get(url, headers=tma(106)).raise_for_status().json()["spectator"]
    spectator = c.get(url, headers=tma(101)).raise_for_status().json()
    assert spectator["spectator"] and "birthdayToday" not in spectator["white"]
    assert spectator["whiteRating"] is None and spectator["blackRating"] is None
    assert spectator["startedAt"] == spectator["now"] == 0 and 0 < spectator["deadline"] <= 300_000  # relative clock only
    version = spectator["version"]
    move = {"version": version, "ply": 0, "move": "e2e4"}
    assert c.post(f"{url}/move", headers=tma(101), json=move).status_code == 404
    c.post(f"{url}/move", headers=tma(white), json=move).raise_for_status()
    latest = c.get(f"{url}?v={version}", headers=tma(101)).raise_for_status().json()
    assert latest["moves"] == ["e2e4"]
    assert c.get(f"{url}?v={latest['version']}", headers=tma(101)).status_code == 204
    c.post(f"{url}/resign", headers=tma(black), json={"version": latest["version"], "ply": 1}).raise_for_status()

    now = core.now()
    con = db.connect(cfg.db_path)
    history = c.get("/api/chess/history", headers=tma(white)).raise_for_status().json()["games"]
    assert [g["id"] for g in history] == [game, game - 1]
    assert c.get(url, headers=tma(white)).raise_for_status().json()["moves"] == ["e2e4"]
    assert c.get(url, headers=tma(101)).raise_for_status().json()["result"] == "w"
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, ?)", (ids[white], ids[101], now))
    assert c.get(url, headers=tma(101)).status_code == 404
    c.delete("/api/chess/player", headers=tma(white)).raise_for_status()
    assert c.get(url, headers=tma(106)).status_code == 404
    con.close()


def test_tournament_roles_link_privacy_application_and_concurrent_seats(on):
    c, cfg = on
    ids = setup(c, cfg)
    tournament = create(c, capacity=2, invited=[ids[103]]).raise_for_status().json()
    code = tournament["code"]
    assert tournament["manage"] and tournament["confirmed"] == 0
    assert tournament["entries"] == []
    assert create(c, 102).status_code == create(c, 106).status_code == 200
    assert all(create(c, tg).status_code == 403 for tg in (103, 104, 105))
    assert not c.get(BASE, headers=tma(104)).json()["canCreate"]
    share = c.post("/api/share", headers=tma(101), json={"kind": "cht", "id": tournament["id"], "link": True}).raise_for_status().json()
    assert share["link"].endswith(f"?startapp=chess_t_{code}") and "Private tournament title" not in share["text"]
    assert c.post("/api/share", headers=tma(105), json={"kind": "cht", "id": tournament["id"], "link": True}).status_code == 403
    assert page(c, code, 104)["entries"] == []
    assert page(c, code, 103)["mine"] is None
    c.delete("/api/chess/player", headers=tma(103)).raise_for_status()
    assert join(c, code, 103).status_code == 403
    assert page(c, code)["entries"] == []
    c.put("/api/chess/player", headers=tma(103), json={"consent": "chess1"}).raise_for_status()
    for tg in (102, 103, 104, 105):
        join(c, code, tg).raise_for_status()
    join(c, code, 103).raise_for_status()
    assert len(page(c, code)["entries"]) == 4
    assert decide(c, code, ids[103], tg=105).status_code == 403
    decide(c, code, ids[105], False).raise_for_status()
    join(c, code, 105).raise_for_status()
    assert page(c, code, 105)["mine"] == "declined"
    with ThreadPoolExecutor(max_workers=3) as pool:
        statuses = list(pool.map(lambda uid: decide(c, code, uid).status_code, [ids[102], ids[103], ids[104]]))
    assert sorted(statuses) == [200, 200, 409]
    assert page(c, code)["confirmed"] == 2
    c.post(f"{BASE}/{code}/start", headers=tma(101)).raise_for_status()
    assert join(c, code, 101).status_code == 409
    con = db.connect(cfg.db_path)
    con.execute("DELETE FROM org_members WHERE user_id = ?", (ids[101],))
    assert c.post(f"{BASE}/{code}/start", headers=tma(101)).status_code == 403
    con.close()


def test_knockout_color_swap_repeat_draw_idempotency_and_advancement(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c, format="knockout", legs=2).raise_for_status().json()["code"]
    setup_page = start(c, code, (102, 103, 104), ids)
    match = next(m for m in setup_page["matches"] if m["round"] == 1 and m["games"])
    assert match["games"][0]["white"] == match["games"][1]["black"]
    assert match["games"][0]["black"] == match["games"][1]["white"]
    assert c.put(f"{BASE}/{code}/games/{match['games'][1]['id']}/ready",
                 headers=tma(next(tg for tg in ids if ids[tg] == match["a"]))).status_code == 409
    game = play(c, code, match["games"][0], ids)
    play(c, code, match["games"][1], ids)
    who = next(tg for tg in ids if ids[tg] == match["games"][0]["white"])
    route = f"/api/chess/games/{game}/accuracy"
    assert c.put(route, headers=tma(who), json={"accuracy": 100}).status_code == 405
    assert all("accuracy" not in r for r in page(c, code)["standings"])
    need = page(c, code)["tieRequests"][0]
    first = make_tie(c, code, need)
    assert make_tie(c, code, need)["tie"] == first["tie"]
    assert first["tournament"]["ties"][0]["control"] == "3+2"
    extra = next(m for m in first["tournament"]["matches"] if m["tie"] == first["tie"])
    play(c, code, extra["games"][0], ids)
    play(c, code, extra["games"][1], ids)
    next_need = page(c, code)["tieRequests"][0]
    assert next_need["after"] == first["tie"]
    second = make_tie(c, code, next_need)
    assert second["tie"] != first["tie"]
    extra = next(m for m in second["tournament"]["matches"] if m["tie"] == second["tie"])
    play(c, code, extra["games"][0], ids, who)
    play(c, code, extra["games"][1], ids, who)
    final = next(m for m in page(c, code)["matches"] if m["round"] == 2 and m["tie"] is None)
    assert ids[who] in (final["a"], final["b"]) and len(final["games"]) == 2
    play(c, code, final["games"][0], ids, who)
    play(c, code, final["games"][1], ids, who)
    finished = page(c, code)
    assert finished["state"] == "finished" and finished["winner"] == ids[who]


def test_round_robin_three_way_tie_then_two_preserve_main_points(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c).raise_for_status().json()["code"]
    first = start(c, code, (102, 103, 104), ids)
    assert len(first["matches"]) == 3
    for match in first["matches"]:
        play(c, code, match["games"][0], ids)
    before = page(c, code)
    need = before["tieRequests"][0]
    assert len(need["players"]) == 3
    tie = make_tie(c, code, need)
    assert make_tie(c, code, need)["tie"] == tie["tie"]
    assert tie["tournament"]["ties"][0]["control"] == "5+3"
    mini = [m for m in tie["tournament"]["matches"] if m["tie"] == tie["tie"]]
    assert len(mini) == 3 and all(len(m["games"]) == 1 for m in mini)
    for m in mini:
        wanted = next((tg for tg in (102, 103) if ids[tg] in (m["a"], m["b"])), None) if ids[104] in (m["a"], m["b"]) else None
        play(c, code, m["games"][0], ids, wanted)
    next_need = page(c, code)["tieRequests"][0]
    assert set(next_need["players"]) == {ids[102], ids[103]}
    last = make_tie(c, code, next_need)
    last_match = next(m for m in last["tournament"]["matches"] if m["tie"] == last["tie"])
    for g in last_match["games"]:
        play(c, code, g, ids, 102)
    standings = page(c, code)["standings"]
    assert [(p["person"]["id"], p["place"], p["points"]) for p in standings] == [
        (ids[102], 1, 1), (ids[103], 2, 1), (ids[104], 3, 1)]


def test_knockout_withdrawn_bye_does_not_get_seeded_into_final(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c, format="knockout").raise_for_status().json()["code"]
    started = start(c, code, (102, 103, 104), ids)
    bye = next(m for m in started["matches"] if m["round"] == 1 and m["done"])
    live = next(m for m in started["matches"] if m["round"] == 1 and m["games"])
    exiting = next(tg for tg in ids if ids[tg] == (bye["a"] or bye["b"]))
    winner = next(tg for tg in ids if ids[tg] == live["a"])
    c.delete("/api/chess/player", headers=tma(exiting)).raise_for_status()
    play(c, code, live["games"][0], ids, winner)
    state = page(c, code)
    final = state["matches"][-1]
    assert ids[winner] in (final["a"], final["b"]) and ids[exiting] not in (final["a"], final["b"])
    assert state["state"] == "finished" and state["winner"] is None  # a one-sided final names no champion


def test_withdrawal_ends_live_tournament_board_and_releases_opponent(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c, format="knockout").raise_for_status().json()["code"]
    match = start(c, code, (102, 103), ids)["matches"][0]
    route = f"{BASE}/{code}/games/{match['games'][0]['id']}/ready"
    c.put(route, headers=tma(102)).raise_for_status()
    gid = c.put(route, headers=tma(103)).raise_for_status().json()["game"]
    c.delete("/api/chess/player", headers=tma(102)).raise_for_status()
    assert c.get("/api/chess", headers=tma(103)).json()["active"] is None
    assert c.get(f"/api/chess/games/{gid}", headers=tma(103)).status_code == 404
    assert page(c, code, 102)["mine"] is None
    state = page(c, code)
    assert state["state"] == "finished" and state["winner"] is None and state["matches"][0]["winner"] is None


def test_legacy_alias_cannot_displace_the_registered_club(on):
    c, cfg = on
    ids = setup(c, cfg)
    con = db.connect(cfg.db_path)
    official = con.execute("SELECT id FROM orgs WHERE slug = 'chesslarpers'").fetchone()[0]
    other = con.execute("SELECT id FROM orgs WHERE slug = 'other_club'").fetchone()[0]
    con.execute("UPDATE orgs SET slug = 'chess-larpers', name = 'Chess Larpers' WHERE id = ?", (official,))
    con.execute("INSERT INTO meta (key, value) VALUES ('slug:chesslarpers', ?)", (str(other),))
    assert tournaments.organizer(con, ids[101]) == official
    assert tournaments.organizer(con, ids[104]) is None
    con.execute("UPDATE orgs SET slug = 'campus-chess' WHERE id = ?", (official,))
    assert tournaments.organizer(con, ids[104]) is None
    con.execute("UPDATE meta SET value = ? WHERE key = 'slug:chesslarpers'", (str(official),))
    assert tournaments.organizer(con, ids[101]) == official
    con.close()


def test_blocking_forfeits_the_blockers_tie_board(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c, format="knockout").raise_for_status().json()["code"]
    board = start(c, code, (102, 103, 104), ids)
    paired = next(m for m in board["matches"] if m["games"])
    play(c, code, paired["games"][0], ids)
    tie = make_tie(c, code, page(c, code)["tieRequests"][0])
    game = next(m["games"][0] for m in tie["tournament"]["matches"] if m["tie"] == tie["tie"])
    a, b = game["white"], game["black"]
    con = db.connect(cfg.db_path)
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (a, b))
    con.close()
    who = next(tg for tg in ids if ids[tg] == b)
    viewer = page(c, code, who)
    pair = next(m for m in viewer["matches"] if m["tie"] == tie["tie"])
    assert pair["a"] is None and pair["games"][0]["canReady"]  # the same Ready as for a banned player: the block stays unseen
    assert c.put(f"{BASE}/{code}/games/{game['id']}/ready", headers=tma(who)).json() == {"game": None}
    state = page(c, code)
    pair = next(m for m in state["matches"] if m["tie"] == tie["tie"])
    assert pair["done"] and pair["winner"] == b  # the blocker forfeits; nothing stalls
    assert next(m for m in state["matches"] if m["id"] == paired["id"])["winner"] == b


@pytest.mark.parametrize("gone", ("block", "ban", "delete"))
def test_hidden_opponent_forfeits_on_the_ready_tap(on, gone):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c).raise_for_status().json()["code"]
    slot = start(c, code, (102, 103), ids)["matches"][0]["games"][0]["id"]
    route = f"{BASE}/{code}/games/{slot}/ready"
    assert c.put(route, headers=tma(102)).raise_for_status().json()["game"] is None
    con = db.connect(cfg.db_path)
    if gone == "block":  # after 102 was ready
        con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (ids[103], ids[102]))
    else:
        con.execute(f"UPDATE users SET {'banned_at' if gone == 'ban' else 'delete_at'} = 1 WHERE id = ?", (ids[103],))
    con.close()
    game = next(g for m in page(c, code, 102)["matches"] for g in m["games"] if g["id"] == slot)
    assert game["canReady"] and not game["ready"] and None in (game["white"], game["black"])
    assert c.put(route, headers=tma(102)).raise_for_status().json() == {"game": None}
    after = page(c, code, 102)
    assert after["matches"][0]["done"] and after["matches"][0]["winner"] == ids[102] and after["state"] == "finished"


def test_stalled_tournament_and_replays_expire(on, monkeypatch):
    c, cfg = on
    ids = setup(c, cfg)
    now = core.now()
    set_clock(monkeypatch, lambda: now)
    open_code = create(c).raise_for_status().json()["code"]
    code = create(c, legs=2).raise_for_status().json()["code"]
    match = start(c, code, (102, 103), ids)["matches"][0]
    gid = play(c, code, match["games"][0], ids)
    assert page(c, code)["state"] == "running"
    now += tournaments.ARCHIVE_LIFE
    con = db.connect(cfg.db_path)
    chess.sweep(con)
    assert c.get(f"{BASE}/{code}", headers=tma(101)).status_code == 404
    assert c.get(f"{BASE}/{open_code}", headers=tma(101)).status_code == 404
    assert con.execute("SELECT COUNT(*) FROM chess_tournament_entries").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM chess_moves WHERE game_id = ?", (gid,)).fetchone()[0] == 0
    con.close()


def test_withdrawal_and_account_deletion_remove_completed_fixture_data(on):
    c, cfg = on
    ids = setup(c, cfg)
    con = db.connect(cfg.db_path)
    for delete in (False, True):
        tour = create(c).raise_for_status().json()
        code = tour["code"]
        match = start(c, code, (102, 103), ids)["matches"][0]
        gid = play(c, code, match["games"][0], ids, winner=102)
        assert page(c, code)["winner"] == ids[102]
        if delete:
            delete_now(c, cfg, tma(102))
        else:
            c.delete(f"{BASE}/{code}/application", headers=tma(102)).raise_for_status()
        after = page(c, code)
        assert ids[102] not in [r["person"]["id"] for r in after["standings"]]
        assert ids[102] not in (after["matches"][0]["a"], after["matches"][0]["b"], after["matches"][0]["winner"])
        assert not after["matches"][0]["games"]
        assert con.execute("SELECT 1 FROM chess_moves WHERE game_id = ?", (gid,)).fetchone() is None
        assert con.execute("SELECT 1 FROM chess_games WHERE id = ?", (gid,)).fetchone() is None

    delete_now(c, cfg, tma(101))
    assert con.execute("SELECT COUNT(*) FROM chess_tournaments").fetchone()[0] == 0
    con.close()


def test_blocked_overdue_board_keeps_its_flag_result_and_is_erased_on_withdrawal(on, monkeypatch):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c).raise_for_status().json()["code"]
    match = start(c, code, (102, 103), ids)["matches"][0]
    route = f"{BASE}/{code}/games/{match['games'][0]['id']}/ready"
    c.put(route, headers=tma(102)).raise_for_status()
    gid = c.put(route, headers=tma(103)).raise_for_status().json()["game"]
    con = db.connect(cfg.db_path)
    deadline = con.execute("SELECT deadline FROM chess_games WHERE id = ?", (gid,)).fetchone()[0]
    con.execute("INSERT INTO blocks (user_id, blocked_id, created_at) VALUES (?, ?, 1)", (ids[102], ids[103]))
    monkeypatch.setattr(chess, "now_ms", lambda: deadline + 100)
    chess.round_due(con)  # the clock ran out before the block: the flag result stands
    assert con.execute("SELECT result FROM chess_games WHERE id = ?", (gid,)).fetchone()[0] == "b"
    assert page(c, code)["matches"][0]["score"] == [0, 1]
    c.delete(f"{BASE}/{code}/application", headers=tma(102)).raise_for_status()
    assert con.execute("SELECT 1 FROM chess_games WHERE id = ?", (gid,)).fetchone() is None
    con.close()


def test_expired_live_board_cannot_hold_players_or_extend_retention(on, monkeypatch):
    c, cfg = on
    ids = setup(c, cfg)
    now = core.now()
    set_clock(monkeypatch, lambda: now)
    code = create(c).raise_for_status().json()["code"]
    match = start(c, code, (102, 103), ids)["matches"][0]
    route = f"{BASE}/{code}/games/{match['games'][0]['id']}/ready"
    c.put(route, headers=tma(102)).raise_for_status()
    gid = c.put(route, headers=tma(103)).raise_for_status().json()["game"]
    con = db.connect(cfg.db_path)
    expires = now + 1
    con.execute("UPDATE chess_tournaments SET expires_at = ? WHERE code = ?", (expires, code))
    now = expires
    assert c.get("/api/chess", headers=tma(102)).raise_for_status().json()["active"] is None
    assert c.get(f"/api/chess/games/{gid}", headers=tma(102)).status_code == 404
    assert c.put("/api/chess/queue", headers=tma(103), json={"search": True}).status_code == 200  # Quick Match frees it
    assert con.execute("SELECT active_game FROM chess_players WHERE user_id = ?", (ids[103],)).fetchone()[0] is None
    with db.tx(con):
        assert chess._ready(con, ids[102])["active_game"] is None
    deadline = con.execute("SELECT deadline FROM chess_games WHERE id = ?", (gid,)).fetchone()[0]
    monkeypatch.setattr(chess, "now_ms", lambda: deadline + 1)
    chess.round_due(con)
    assert con.execute("SELECT state, expires_at FROM chess_tournaments WHERE code = ?", (code,)).fetchone()[:] == ("running", expires)
    chess.sweep(con)
    assert con.execute("SELECT 1 FROM chess_games WHERE id = ?", (gid,)).fetchone() is None
    con.close()


def test_knockout_erasure_of_either_player_publishes_no_result(on):
    c, cfg = on
    ids = setup(c, cfg)
    con = db.connect(cfg.db_path)
    # (winner, loser, who goes, how): both sides, by withdrawal and by account deletion
    for won, lost, gone, how in ((102, 103, 103, "leave"), (102, 103, 102, "leave"),
                                 (104, 105, 105, "delete"), (102, 103, 102, "delete")):
        code = create(c, format="knockout").raise_for_status().json()["code"]
        match = start(c, code, (won, lost), ids)["matches"][0]
        gid = play(c, code, match["games"][0], ids, winner=won)
        assert page(c, code)["winner"] == ids[won]
        if how == "delete":
            delete_now(c, cfg, tma(gone))
        else:
            c.delete(f"{BASE}/{code}/application", headers=tma(gone)).raise_for_status()
        stays = won if gone == lost else lost
        for viewer in (101, stays):
            after = page(c, code, viewer)
            final = after["matches"][0]
            assert after["winner"] is None and final["winner"] is None, (won, gone, how)
            assert final["score"] == [0, 0] and not final["games"]
            assert ids[gone] not in (final["a"], final["b"])
            assert ids[gone] not in [r["person"]["id"] for r in after["standings"]] + [p["id"] for p in after["players"]]
        assert con.execute("SELECT 1 FROM chess_games WHERE id = ?", (gid,)).fetchone() is None
    con.close()


def test_any_current_organizer_manages_and_can_drop_a_confirmed_entrant(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c).raise_for_status().json()["code"]
    join(c, code, 103).raise_for_status()
    con = db.connect(cfg.db_path)
    con.execute("DELETE FROM org_members WHERE user_id = ?", (ids[101],))  # the creator loses the role
    con.close()
    assert decide(c, code, ids[103]).status_code == 403
    assert page(c, code, 102)["manage"] and code in [i["code"] for i in c.get(BASE, headers=tma(102)).json()["items"]]
    decide(c, code, ids[103], tg=102).raise_for_status()
    assert decide(c, code, ids[103], False, tg=105).status_code == 403
    decide(c, code, ids[103], False, tg=102).raise_for_status()  # a confirmed entrant can still be dropped before start
    assert page(c, code, 103)["mine"] == "declined" and page(c, code, 102)["confirmed"] == 0
    assert decide(c, code, ids[103], tg=102).status_code == 404  # declined stays declined


def test_withdrawal_after_a_finished_round_robin_offers_no_tie_break(on):
    c, cfg = on
    ids = setup(c, cfg)
    code = create(c).raise_for_status().json()["code"]
    board = start(c, code, (102, 103, 104), ids)
    players = {uid: tg for tg, uid in ids.items()}
    for m in board["matches"]:
        pair = {players[m["a"]], players[m["b"]]}
        play(c, code, m["games"][0], ids, winner=102 if 102 in pair else None)
    state = page(c, code)
    assert state["state"] == "finished" and state["winner"] == ids[102]
    c.delete(f"{BASE}/{code}/application", headers=tma(102)).raise_for_status()
    state = page(c, code)
    assert state["state"] == "finished" and state["tieRequests"] == [] and state["winner"] is None
