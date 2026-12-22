"""Turn a game into a timed script that both the 2D and 3D renderers follow.

Hard must not mean impossible, so every clip comes with a proof that its moves can be
recovered from the frames a model is shown (see `evidence`).
"""
from __future__ import annotations

import math
import random

import chess

VIDEO_FPS = 10
SAMPLE_FPS = 2
STEP = 1 / SAMPLE_FPS
EVERY = VIDEO_FPS // SAMPLE_FPS   # one video frame in this many is shown to the model
LEAD_IN = 1.0
TAIL = 1.0
MAX_FRAMES = 96                   # Claude Code silently drops images above about 100 for some models

# plies:  half-moves in the clip
# motion: seconds a piece is moving
# gap:    seconds from the start of one move to the start of the next
# reach:  seconds a hand needs to arrive before a move and to leave after it (3D)
# hidden: most half-moves that may pass between two frames with everything standing still
# boards: games on screen at the same time
LEVELS = {
    1: dict(name="blitz", plies=40, motion=0.6, gap=(1.05, 1.15), reach=0.3, hidden=1, boards=1),
    2: dict(name="bullet", plies=56, motion=0.4, gap=(0.6, 0.85), reach=0.2, hidden=2, boards=1),
    3: dict(name="scramble", plies=72, motion=0.3, gap=(0.45, 0.65), reach=0.2, hidden=2, boards=1),
    4: dict(name="split screen", plies=48, motion=0.4, gap=(0.7, 0.95), reach=0.2, hidden=2, boards=4),
}


def _tick(x: float) -> int:
    return round(x * VIDEO_FPS)


def describe(board: chess.Board, m: chess.Move) -> dict:
    """Everything a renderer needs to draw one move."""
    ev = dict(uci=m.uci(), san=board.san(m), color="w" if board.turn else "b", piece=board.piece_at(m.from_square).symbol(),
              frm=chess.square_name(m.from_square), to=chess.square_name(m.to_square))
    if board.is_en_passant(m):
        ev["captured"] = chess.square_name(chess.square(chess.square_file(m.to_square), chess.square_rank(m.from_square)))
    elif board.is_capture(m):
        ev["captured"] = ev["to"]
    if m.promotion:
        ev["promotion"] = chess.piece_symbol(m.promotion)
    if board.is_castling(m):
        rank, short = chess.square_rank(m.from_square), chess.square_file(m.to_square) == 6
        ev["rook"] = [chess.square_name(chess.square(7 if short else 0, rank)), chess.square_name(chess.square(5 if short else 3, rank))]
    return ev


def build(start_fen: str, moves: list[str], level: int, seed: int, pauses: dict[int, float] | None = None) -> tuple[dict, float]:
    """Time every move and give the clip length. `pauses` adds seconds after given moves, where the proof needs a clearer look."""
    rng, cfg, pauses = random.Random(f"timeline-{seed}"), LEVELS[level], pauses or {}
    board, t0, events, unseen = chess.Board(start_fen), _tick(LEAD_IN), [], 0
    for i, u in enumerate(moves):
        m = chess.Move.from_uci(u)
        ev = describe(board, m)
        extra = 2 if "rook" in ev else 0
        t1 = t0 + _tick(cfg["motion"]) + extra
        ev.update(t0=t0 / VIDEO_FPS, t1=t1 / VIDEO_FPS)
        events.append(ev)
        board.push(m)
        nxt = max(t0 + _tick(rng.uniform(*cfg["gap"])) + extra + _tick(pauses.get(i, 0)), t1 + 1)
        first_still = -(-(t1 + 1) // EVERY) * EVERY      # first sampled frame after the piece lands
        unseen = 0 if first_still < nxt else unseen + 1
        if unseen >= cfg["hidden"]:
            nxt, unseen = first_still + 1, 0
        t0 = nxt
    duration = math.ceil((events[-1]["t1"] + TAIL) / STEP) * STEP
    return dict(start_fen=start_fen, final_fen=board.fen(), events=events), duration


def sample_times(duration: float) -> list[float]:
    return [i * STEP for i in range(int(round(duration / STEP)))]


def still_samples(events: list[dict], duration: float) -> list[tuple[float, int]]:
    """Sampled times when no piece is moving, with the number of moves completed by then."""
    out = []
    for t in sample_times(duration):
        if not any(e["t0"] < t - 1e-9 and t < e["t1"] + 0.1 - 1e-9 for e in events):
            out.append((t, sum(e["t1"] <= t for e in events)))
    return out


def paths(board: chess.Board, target: str, n: int, limit: int = 2) -> list[list[str]]:
    """Legal move sequences of length n from `board` to the piece layout `target` (stops at `limit`)."""
    want, found = chess.BaseBoard(target).piece_map(), []

    def go(b, left, line):
        if len(found) >= limit:
            return
        have = b.piece_map()
        wrong = sum(have.get(s) != want.get(s) for s in have.keys() | want.keys())
        if left == 0:
            if wrong == 0:
                found.append(line)
            return
        if wrong > 4 * left:       # one move changes at most four squares (castling)
            return
        for m in list(b.legal_moves):
            b.push(m)
            go(b, left - 1, line + [m.uci()])
            b.pop()

    go(board.copy(stack=False), n, [])
    return found


def evidence(game: dict, level: int, duration: float, visible=None) -> tuple[list[float], int | None]:
    """Prove that still frames alone fix the whole move list.

    Walk through the sampled frames in which nothing moves. A frame counts only if every piece moved
    since the last counted frame can be seen in it (`visible(t, squares)`). Between two counted frames
    at most `hidden` moves may pass, and exactly one legal sequence may connect them.

    Returns the counted times and, if the proof fails, the index of the move that needs a pause.
    """
    hidden, used, last, board = LEVELS[level]["hidden"], [], 0, chess.Board(game["start_fen"])
    total = len(game["events"])
    for t, n in still_samples(game["events"], duration):
        if n == last:
            continue
        step = game["events"][last:n]
        after, moved = board.copy(), set()
        for e in step:
            after.push_uci(e["uci"])
            moved.discard(e["frm"])
            moved.add(e["to"])
            if e.get("captured") and e["captured"] != e["to"]:
                moved.discard(e["captured"])
            if e.get("rook"):
                moved.add(e["rook"][1])
        if visible and not visible(t, moved):
            continue
        if n - last > hidden:
            return used, last + hidden - 1
        k = n - last
        routes = paths(board, after.board_fen(), k) + (paths(board, after.board_fen(), k - 2) if k > 2 else [])
        if routes != [[e["uci"] for e in step]]:
            return used, last
        used.append(t)
        board, last = after, n
    return used, None if last == total else min(last + hidden, total) - 1
