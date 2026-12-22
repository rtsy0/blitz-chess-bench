"""Checks on the published answer keys. These replay every game from what a frame can show."""
import json
from pathlib import Path

import chess
import pytest

from blitzbench import timeline

ROOT = Path(__file__).resolve().parent.parent
CLIPS = [json.loads(l) for f in sorted((ROOT / "data").glob("*/clips.jsonl")) for l in f.open()]
by_id = pytest.mark.parametrize("c", CLIPS, ids=[c["id"] for c in CLIPS])
GAMES = [(c, b) for c in CLIPS for b in c["boards"]]
by_game = pytest.mark.parametrize("c, g", GAMES, ids=[f"{c['id']}-{c['boards'].index(g)}" for c, g in GAMES])


@by_game
def test_key_is_a_legal_game(c, g):
    b = chess.Board(g["start_fen"])
    for e in g["events"]:
        m = chess.Move.from_uci(e["uci"])
        assert m in b.legal_moves and b.san(m) == e["san"]
        b.push(m)
    assert b.fen() == g["final_fen"]


@by_game
def test_moves_can_be_recovered_from_the_evidence_frames(c, g):
    """Replay each game using only the piece layout at the listed evidence times.

    Written separately from the builder: a plain search over legal moves, with no pruning.
    """
    shown = set(timeline.sample_times(c["duration"]))
    b, last, line = chess.Board(g["start_fen"]), 0, []
    for t in g["evidence_times"]:
        assert t in shown and not any(e["t0"] < t < e["t1"] for e in g["events"])
        n = sum(e["t1"] <= t for e in g["events"])
        assert 1 <= n - last <= timeline.LEVELS[c["level"]]["hidden"]
        after = b.copy()
        for e in g["events"][last:n]:
            after.push_uci(e["uci"])
        routes = [[]]
        for _ in range(n - last):
            grown = []
            for r in routes:
                x = b.copy()
                for u in r:
                    x.push_uci(u)
                grown += [r + [m.uci()] for m in x.legal_moves]
            routes = grown
        fits = []
        for r in routes:
            x = b.copy()
            for u in r:
                x.push_uci(u)
            if x.board_fen() == after.board_fen():
                fits.append(r)
        assert len(fits) == 1
        line += fits[0]
        b, last = after, n
    assert line == [e["uci"] for e in g["events"]]


@by_id
def test_frame_budget(c):
    assert len(timeline.sample_times(c["duration"])) <= timeline.MAX_FRAMES


def test_tracks_share_the_same_games():
    games = {}
    for c in CLIPS:
        games.setdefault(c["game"], []).append(c)
    for pair in games.values():
        assert sorted(c["track"] for c in pair) == ["2d", "3d"]
        assert [b["events"] for b in pair[0]["boards"]] == [b["events"] for b in pair[1]["boards"]] and pair[0]["duration"] == pair[1]["duration"]


@by_id
def test_video_is_complete(c):
    from imageio_ffmpeg import count_frames_and_secs
    frames, _ = count_frames_and_secs(str(ROOT / c["video"]))
    assert frames == round(c["duration"] * c["fps"])
