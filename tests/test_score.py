import json

import chess
import pytest

from blitzbench import score as S
from blitzbench import timeline


def clip(sans, fen=chess.STARTING_FEN):
    b, ucis = chess.Board(fen), []
    for s in sans:
        m = b.parse_san(s)
        ucis.append(m.uci())
        b.push(m)
    game, seconds = timeline.build(fen, ucis, 1, 1)
    return dict(boards=[game], duration=seconds)


def reply(moves, final="8/8/8/8/8/8/8/8"):
    return "Some thoughts {not json}\n" + json.dumps(dict(moves=moves, final_position=final))


GAME = ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Bxc6", "dxc6", "O-O", "f6"]


def test_perfect_reply():
    c = clip(GAME)
    r = S.score(c, reply(GAME, c["boards"][0]["final_fen"].split()[0]))
    assert r["exact"] and r["prefix"] == 1 and r["move_match"] == 1 and r["final_exact"] and r["final_board"] == 1


def test_prefix_stops_at_first_error_but_move_match_sees_the_rest():
    r = S.score(clip(GAME), reply(GAME[:4] + ["Bc4"] + GAME[5:]))
    assert r["correct_prefix"] == 4 and r["prefix"] == pytest.approx(.4) and r["move_match"] == pytest.approx(.9)
    assert r["boards"][0]["first_error"] == dict(index=4, wanted="Bb5", got="Bc4") and not r["exact"]


def test_missing_and_extra_moves_are_not_exact():
    c = clip(GAME)
    short, long = S.score(c, reply(GAME[:-1])), S.score(c, reply(GAME + ["Re1"]))
    assert short["prefix"] == pytest.approx(.9) and not short["exact"]
    assert long["prefix"] == 1 and not long["exact"] and long["move_match"] < 1


@pytest.mark.parametrize("alt", [
    ["1. e4", "1... e5", "g1f3", "Nc6", "Bb5", "a6", "Bc6", "dxc6", "0-0", "f6"],
    ["e2e4", "e7e5", "g1f3", "b8c6", "f1b5", "a7a6", "b5c6", "d7c6", "e1g1", "f7f6"],
    ["e4!", "e5?!", "Nf3", "Nc6", "Bb5", "a6", "Bxc6+", "dxc6", "O-O", "f6#"],
])
def test_harmless_notation_differences(alt):
    assert S.score(clip(GAME), reply(alt))["exact"]


def test_start_and_end_square_notation():
    alt = ["e2e4", "e7-e5", "Ng1f3", "Nb8-c6", "Bf1b5", "a7a6", "Bb5xc6", "d7c6", "O-O", "f7f6"]
    r = S.score(clip(GAME), reply(alt))
    assert r["exact"] and r["move_match"] == 1


def test_move_match_checks_start_square_when_given():
    r = S.score(clip(GAME), reply(["e2e4", "e7e5", "Ne1f3", "Nb8c6", "Bf1b5", "a7a6", "Bb5xc6", "d7c6", "O-O-O", "f7f6"]))
    assert r["move_match"] == pytest.approx(.8)


@pytest.mark.parametrize("w", ["a8=Q", "a7a8=Q", "a7-a8Q", "a8Q", "a8=q", "a8(Q)", "a7a8q", "a8=Q+"])
def test_promotion_spellings(w):
    assert S.score(clip(["a8=Q"], "7k/P7/8/8/8/8/8/K7 w - - 0 1"), reply([w]))["exact"]


def test_wrong_promotion_piece_and_ambiguous_move_are_wrong():
    assert S.score(clip(["a8=Q"], "7k/P7/8/8/8/8/8/K7 w - - 0 1"), reply(["a8=R"]))["prefix"] == 0
    two_knights = "7k/8/8/8/8/5N2/8/KN6 w - - 0 1"
    assert S.score(clip(["Nbd2"], two_knights), reply(["Nd2"]))["prefix"] == 0


def test_en_passant():
    fen = "7k/8/8/8/Pp6/8/8/K7 b - a3 0 1"
    c = clip(["bxa3"], fen)
    assert c["boards"][0]["events"][0]["captured"] == "a4"
    assert S.score(c, reply(["bxa3 e.p."]))["exact"]


@pytest.mark.parametrize("bad", ["", None, "I can't tell.", '{"moves": "e4 e5"}', '{"moves": ["e4"', "[1,2]"])
def test_unreadable_replies_score_zero(bad):
    r = S.score(clip(GAME), bad)
    assert not r["parsed"] and r["prefix"] == 0 and not r["exact"]


def test_odd_entries_do_not_crash():
    r = S.score(clip(GAME), json.dumps(dict(moves=["e4", None, 5, "--", {"a": 1}], final_position=None)))
    assert r["correct_prefix"] == 1 and r["final_board"] == 0


def test_last_json_wins():
    assert S.score(clip(GAME), reply(["d4"]) + "\nCorrection:\n" + reply(GAME))["exact"]


def test_blank_board_gets_no_credit():
    assert S.score(clip(GAME), reply(GAME, "8/8/8/8/8/8/8/8"))["final_board"] == 0


def test_split_screen_averages_the_four_games():
    c = dict(boards=[clip(GAME)["boards"][0] for _ in range(4)])
    good = dict(moves=GAME, final_position=c["boards"][0]["final_fen"].split()[0])
    r = S.score(c, "Notes {A}\n" + json.dumps(dict(A=good, B=dict(moves=GAME[:5]), C=dict(moves=[]), D="?")))
    assert r["parsed"] and not r["exact"] and r["prefix"] == pytest.approx((1 + .5 + 0 + 0) / 4)
    assert r["correct_prefix"] == 15 and r["n_moves"] == 40 and r["final_board"] == .25
    assert S.score(c, json.dumps(dict(A=good, B=good, C=good, D=good)))["exact"]
    assert not S.score(c, reply(GAME))["parsed"]


# One game with en passant, castling on both sides and a knight promotion.
TRICKY = "4k2r/P4p1p/8/3pP3/8/8/4N2P/R3K2R w KQk d6 0 1"


def tricky():
    from blitzbench.timeline import describe
    board, events = chess.Board(TRICKY), []
    for u in ["e5d6", "h7h6", "e1g1", "e8g8", "a7a8n"]:
        m = chess.Move.from_uci(u)
        assert m in board.legal_moves
        events.append(describe(board, m))
        board.push(m)
    return dict(boards=[dict(start_fen=TRICKY, final_fen=board.fen(), events=events)])


@pytest.mark.parametrize("moves", [
    ["e5d6", "h7h6", "O-O", "O-O", "a7a8=N"],
    ["exd6", "h6", "0-0", "0-0", "a8=N"],
    ["e5xd6 e.p.", "h7-h6", "Ke1g1", "Ke8g8", "a7a8N"],
    ["1. e5d6", "1... h7h6", "2. O-O+", "e8g8", "a7-a8=n"],
    ["exd6e.p.", "h7h6", "O-O", "O-O", "a8(N)"],
])
def test_right_moves_in_other_notations_count(moves):
    c = tricky()
    r = S.score(c, "Here {goes}:\n```json\n" + json.dumps(dict(moves=moves, final_position=c["boards"][0]["final_fen"])) + "\n```\nDone.")
    assert (r["prefix"], r["move_match"], r["exact"], r["final_exact"]) == (1, 1, True, True)


@pytest.mark.parametrize("moves,right", [
    (["e5d6", "h7h6", "O-O-O", "O-O", "a7a8=N"], 2),      # wrong side
    (["e5d6", "h7h6", "O-O", "O-O", "a7a8=Q"], 4),        # wrong promotion
    (["e5d6", "h7h6", "O-O", "O-O", "a7a8"], 4),          # promotion not named
    (["e5d6", "h7h5", "O-O", "O-O", "a7a8=N"], 1),        # wrong square
    (["e5d6", "h7h6", "O-O", "O-O", "a7a8=N", "g8h8"], 5),  # one move too many: full prefix but not exact
])
def test_wrong_moves_do_not(moves, right):
    r = S.score(tricky(), json.dumps(dict(moves=moves)))
    assert r["correct_prefix"] == right and not r["exact"] and r["move_match"] < 1


def test_missing_closing_brackets_at_the_very_end_are_forgiven():
    from blitzbench.score import parse_reply
    full = '{"A": {"moves": ["e2e4"], "final_position": "8/8"}, "B": {"moves": ["d2d4"], "final_position": "8/8"}}'
    assert parse_reply("Here: " + full[:-1], 4) == parse_reply(full, 4)
    assert parse_reply('{"moves": ["e2e4", "e7e5"]', 1) == {"moves": ["e2e4", "e7e5"]}
    # Not a repair kit: a broken middle or a list cut off mid-move stays unreadable.
    assert parse_reply('{"moves": ["e2e4" "e7e5"], "final_position": "8/8"', 1) is None
    assert parse_reply('{"moves": ["e2e4", "e7', 1) is None
